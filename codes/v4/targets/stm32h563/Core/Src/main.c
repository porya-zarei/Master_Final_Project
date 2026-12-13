/* CCR V4 Target 1 (NUCLEO-H563ZI, STM32H563ZIT6, 250 MHz Cortex-M33) firmware.
 * Bare-metal ICD_V4 COBS+CRC16 controller over STLINK-V3EC USART3 (PD8/PD9, GPDMA1_CH0).
 * Zero heap (malloc absent), zero soft-double, zero printf in control loop.
 */
#include "main.h"
#include "ccr_controller_v4.h"
#include "ccr_weights_f32.h"
#include "ccr_icd_v4.h"
#include "ccr_cobs.h"
#include "ccr_crc_v4.h"

#include <math.h>
#include <string.h>

#ifndef CCR_GIT_COMMIT_STR
#define CCR_GIT_COMMIT_STR "v4-p2  "
#endif

#ifndef CCR_COMPILER_ID_STR
#define CCR_COMPILER_ID_STR "arm-gcc-12.3.1-m33-f32"
#endif

extern uint32_t _sstack;
extern uint32_t _estack;
extern uint8_t __flash_image_end__;

UART_HandleTypeDef huart3;
DMA_HandleTypeDef hdma_usart3_rx;
TIM_HandleTypeDef htim2;
TIM_HandleTypeDef htim6;
IWDG_HandleTypeDef hiwdg;

volatile uint32_t g_tim2_high = 0u;
volatile uint8_t g_step_5hz_flag = 0u;

/* GPDMA1 circular linked-list RX objects polled directly from main loop */
#define DMA_RX_BUF_SIZE 1024u

static DMA_NodeTypeDef s_dma_rx_node;
static DMA_QListTypeDef s_dma_rx_qlist;
static volatile uint8_t s_dma_rx_buf[DMA_RX_BUF_SIZE];
static uint16_t s_dma_last_pos = 0u;

/* Frame assembly & TX scratch */
static uint8_t s_cobs_pkt[512];
static size_t s_cobs_len = 0u;
static uint8_t s_raw_rx[512];
static uint8_t s_raw_tx[512];
static uint8_t s_cobs_tx[540];

/* Controller & ICD_V4 session state */
static ccr_controller_v4_t s_ctrl_v4;
static ccr_cmd_t s_last_good_cmd;
static uint8_t s_has_last_cmd = 0u;
static uint32_t s_last_seq = 0u;
static uint8_t s_has_seq = 0u;
static uint8_t s_run_mode = CCR_V4_RUN_MODE_L;
static uint16_t s_crc_err_count = 0u;
static uint16_t s_missed_steps = 0u;
static uint16_t s_consec_miss = 0u;
static uint8_t s_in_safe_hold = 0u;
static uint8_t s_binary_sha256[32];

uint32_t t1_dwt_now(void) {
    return DWT->CYCCNT;
}

static void dwt_init(void) {
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0u;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

static uint64_t t1_uptime_us(void) {
    uint32_t h1, lo, h2;
    do {
        h1 = g_tim2_high;
        lo = __HAL_TIM_GET_COUNTER(&htim2);
        h2 = g_tim2_high;
    } while (h1 != h2);
    return (((uint64_t)h1) << 32) | (uint64_t)lo;
}

static uint32_t t1_stack_hwm_bytes(void) {
    const uint32_t *p = &_sstack;
    const uint32_t *top = &_estack;
    while (p < top && *p == 0xA5A5A5A5u) {
        p++;
    }
    return (uint32_t)((const uint8_t *)top - (const uint8_t *)p);
}

static float u64_us_to_f32_s(uint64_t t_us) {
    uint32_t sec = (uint32_t)(t_us / 1000000ULL);
    uint32_t rem = (uint32_t)(t_us - ((uint64_t)sec * 1000000ULL));
    return (float)sec + ((float)rem * 1e-6f);
}

void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim) {
    if (htim->Instance == TIM2) {
        g_tim2_high++;
    } else if (htim->Instance == TIM6) {
        g_step_5hz_flag = 1u;
    }
}

void Error_Handler(void) {
    __disable_irq();
    GPIOG->BSRR = GPIO_PIN_4;
    while (1) {
    }
}

static void SystemClock_Config(void) {
    RCC_OscInitTypeDef osc = {0};
    RCC_ClkInitTypeDef clk = {0};

    __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE0);
    while (!__HAL_PWR_GET_FLAG(PWR_FLAG_VOSRDY)) {
    }

    /* Try STLINK MCO 8 MHz HSE_BYPASS -> PLL1 250 MHz; fallback to HSI 64 MHz if MCO absent */
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState = RCC_HSE_BYPASS;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLL1_SOURCE_HSE;
    osc.PLL.PLLM = 2u;
    osc.PLL.PLLN = 125u;
    osc.PLL.PLLP = 2u;
    osc.PLL.PLLQ = 2u;
    osc.PLL.PLLR = 2u;
    osc.PLL.PLLFRACN = 0u;
    osc.PLL.PLLRGE = RCC_PLL1_VCIRANGE_2;
    osc.PLL.PLLVCOSEL = RCC_PLL1_VCORANGE_WIDE;

    if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
        memset(&osc, 0, sizeof(osc));
        osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
        osc.HSIState = RCC_HSI_ON;
        osc.HSIDiv = RCC_HSI_DIV1;
        osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
        osc.PLL.PLLState = RCC_PLL_ON;
        osc.PLL.PLLSource = RCC_PLL1_SOURCE_HSI;
        osc.PLL.PLLM = 16u;
        osc.PLL.PLLN = 125u;
        osc.PLL.PLLP = 2u;
        osc.PLL.PLLQ = 2u;
        osc.PLL.PLLR = 2u;
        osc.PLL.PLLFRACN = 0u;
        osc.PLL.PLLRGE = RCC_PLL1_VCIRANGE_2;
        osc.PLL.PLLVCOSEL = RCC_PLL1_VCORANGE_WIDE;
        if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
            Error_Handler();
        }
    }

    clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK |
                    RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2 | RCC_CLOCKTYPE_PCLK3;
    clk.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
    clk.APB1CLKDivider = RCC_HCLK_DIV1;
    clk.APB2CLKDivider = RCC_HCLK_DIV1;
    clk.APB3CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_5) != HAL_OK) {
        Error_Handler();
    }
}

static void GPIO_Init(void) {
    GPIO_InitTypeDef gp = {0};
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOG_CLK_ENABLE();

    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_5, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_0, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(GPIOG, GPIO_PIN_4, GPIO_PIN_RESET);

    gp.Pin = GPIO_PIN_5;
    gp.Mode = GPIO_MODE_OUTPUT_PP;
    gp.Pull = GPIO_NOPULL;
    gp.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    HAL_GPIO_Init(GPIOA, &gp);

    gp.Pin = GPIO_PIN_0;
    gp.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOB, &gp);

    gp.Pin = GPIO_PIN_4;
    HAL_GPIO_Init(GPIOG, &gp);
}

static void TIM2_TIM6_Init(void) {
    __HAL_RCC_TIM2_CLK_ENABLE();
    __HAL_RCC_TIM6_CLK_ENABLE();

    /* TIM2: 250 MHz / 250 = 1 MHz 32-bit uptime counter */
    htim2.Instance = TIM2;
    htim2.Init.Prescaler = 249u;
    htim2.Init.CounterMode = TIM_COUNTERMODE_UP;
    htim2.Init.Period = 0xFFFFFFFFu;
    htim2.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
    htim2.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
    if (HAL_TIM_Base_Init(&htim2) != HAL_OK) {
        Error_Handler();
    }
    HAL_NVIC_SetPriority(TIM2_IRQn, 1u, 0u);
    HAL_NVIC_EnableIRQ(TIM2_IRQn);
    if (HAL_TIM_Base_Start_IT(&htim2) != HAL_OK) {
        Error_Handler();
    }

    /* TIM6: 250 MHz / 25000 = 10 kHz -> ARR = 1999 => 5 Hz (200 ms) */
    htim6.Instance = TIM6;
    htim6.Init.Prescaler = 24999u;
    htim6.Init.CounterMode = TIM_COUNTERMODE_UP;
    htim6.Init.Period = 1999u;
    htim6.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
    if (HAL_TIM_Base_Init(&htim6) != HAL_OK) {
        Error_Handler();
    }
    HAL_NVIC_SetPriority(TIM6_IRQn, 3u, 0u);
    HAL_NVIC_EnableIRQ(TIM6_IRQn);
    if (HAL_TIM_Base_Start_IT(&htim6) != HAL_OK) {
        Error_Handler();
    }
}

static void USART3_DMA_Init(void) {
    GPIO_InitTypeDef gp = {0};
    DMA_NodeConfTypeDef ncfg = {0};

    __HAL_RCC_GPIOD_CLK_ENABLE();
    __HAL_RCC_USART3_CLK_ENABLE();
    __HAL_RCC_GPDMA1_CLK_ENABLE();

    gp.Pin = GPIO_PIN_8 | GPIO_PIN_9;
    gp.Mode = GPIO_MODE_AF_PP;
    gp.Pull = GPIO_PULLUP;
    gp.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    gp.Alternate = GPIO_AF7_USART3;
    HAL_GPIO_Init(GPIOD, &gp);

    /* Configure GPDMA1 Channel 0 in circular linked-list mode for zero-gap RX */
    memset(&ncfg, 0, sizeof(ncfg));
    ncfg.NodeType = DMA_GPDMA_LINEAR_NODE;
    ncfg.Init.Request = GPDMA1_REQUEST_USART3_RX;
    ncfg.Init.BlkHWRequest = DMA_BREQ_SINGLE_BURST;
    ncfg.Init.Direction = DMA_PERIPH_TO_MEMORY;
    ncfg.Init.SrcInc = DMA_SINC_FIXED;
    ncfg.Init.DestInc = DMA_DINC_INCREMENTED;
    ncfg.Init.SrcDataWidth = DMA_SRC_DATAWIDTH_BYTE;
    ncfg.Init.DestDataWidth = DMA_DEST_DATAWIDTH_BYTE;
    ncfg.Init.Priority = DMA_LOW_PRIORITY_HIGH_WEIGHT;
    ncfg.Init.SrcBurstLength = 1u;
    ncfg.Init.DestBurstLength = 1u;
    ncfg.Init.TransferAllocatedPort = DMA_SRC_ALLOCATED_PORT0 | DMA_DEST_ALLOCATED_PORT0;
    ncfg.Init.TransferEventMode = DMA_TCEM_BLOCK_TRANSFER;
    ncfg.Init.Mode = DMA_NORMAL;
    ncfg.DataHandlingConfig.DataExchange = DMA_EXCHANGE_NONE;
    ncfg.DataHandlingConfig.DataAlignment = DMA_DATA_RIGHTALIGN_ZEROPADDED;
    ncfg.TriggerConfig.TriggerPolarity = DMA_TRIG_POLARITY_MASKED;
    ncfg.SrcAddress = (uint32_t)&USART3->RDR;
    ncfg.DstAddress = (uint32_t)s_dma_rx_buf;
    ncfg.DataSize = DMA_RX_BUF_SIZE;

    if (HAL_DMAEx_List_ResetQ(&s_dma_rx_qlist) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_DMAEx_List_BuildNode(&ncfg, &s_dma_rx_node) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_DMAEx_List_InsertNode_Tail(&s_dma_rx_qlist, &s_dma_rx_node) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_DMAEx_List_SetCircularMode(&s_dma_rx_qlist) != HAL_OK) {
        Error_Handler();
    }

    hdma_usart3_rx.Instance = GPDMA1_Channel0;
    hdma_usart3_rx.InitLinkedList.Priority = DMA_LOW_PRIORITY_HIGH_WEIGHT;
    hdma_usart3_rx.InitLinkedList.LinkStepMode = DMA_LSM_FULL_EXECUTION;
    hdma_usart3_rx.InitLinkedList.LinkAllocatedPort = DMA_LINK_ALLOCATED_PORT0;
    hdma_usart3_rx.InitLinkedList.TransferEventMode = DMA_TCEM_BLOCK_TRANSFER;
    hdma_usart3_rx.InitLinkedList.LinkedListMode = DMA_LINKEDLIST_CIRCULAR;
    if (HAL_DMAEx_List_Init(&hdma_usart3_rx) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_DMAEx_List_LinkQ(&hdma_usart3_rx, &s_dma_rx_qlist) != HAL_OK) {
        Error_Handler();
    }

    __HAL_LINKDMA(&huart3, hdmarx, hdma_usart3_rx);

    huart3.Instance = USART3;
    huart3.Init.BaudRate = 921600u;
    huart3.Init.WordLength = UART_WORDLENGTH_8B;
    huart3.Init.StopBits = UART_STOPBITS_1;
    huart3.Init.Parity = UART_PARITY_NONE;
    huart3.Init.Mode = UART_MODE_TX_RX;
    huart3.Init.HwFlowCtl = UART_HWCONTROL_NONE;
    huart3.Init.OverSampling = UART_OVERSAMPLING_16;
    huart3.Init.OneBitSampling = UART_ONE_BIT_SAMPLE_DISABLE;
    huart3.Init.ClockPrescaler = UART_PRESCALER_DIV1;
    huart3.AdvancedInit.AdvFeatureInit = UART_ADVFEATURE_NO_INIT;
    if (HAL_UART_Init(&huart3) != HAL_OK) {
        Error_Handler();
    }

    USART3->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF | USART_ICR_PECF | USART_ICR_IDLECF;
    if (HAL_DMAEx_List_Start(&hdma_usart3_rx) != HAL_OK) {
        Error_Handler();
    }
    SET_BIT(USART3->CR3, USART_CR3_DMAR);
}

static void IWDG_Init(void) {
    /* LSI = 32 kHz, /32 = 1 kHz, Reload = 1000 => ~1.0 s timeout */
    hiwdg.Instance = IWDG;
    hiwdg.Init.Prescaler = IWDG_PRESCALER_32;
    hiwdg.Init.Reload = 1000u;
    hiwdg.Init.Window = IWDG_WINDOW_DISABLE;
    if (HAL_IWDG_Init(&hiwdg) != HAL_OK) {
        Error_Handler();
    }
}

static void send_cobs_frame(uint8_t msg_type, uint32_t seq, uint16_t flags, const void *payload, uint16_t plen) {
    ccr_v4_hdr_t hdr;
    hdr.magic = CCR_V4_MAGIC;
    hdr.version = CCR_V4_VERSION;
    hdr.msg_type = msg_type;
    hdr.payload_len = plen;
    hdr.seq = seq;
    hdr.flags = flags;

    memcpy(s_raw_tx, &hdr, sizeof(hdr));
    if (plen > 0u && payload != NULL) {
        memcpy(s_raw_tx + sizeof(hdr), payload, plen);
    }
    size_t body_len = sizeof(hdr) + (size_t)plen;
    uint16_t crc = ccr_v4_crc16_ccitt(s_raw_tx, body_len);
    s_raw_tx[body_len] = (uint8_t)(crc & 0xFFu);
    s_raw_tx[body_len + 1u] = (uint8_t)((crc >> 8) & 0xFFu);

    size_t clen = ccr_cobs_encode(s_raw_tx, body_len + 2u, s_cobs_tx, sizeof(s_cobs_tx) - 1u);
    if (clen == 0u) {
        return;
    }
    s_cobs_tx[clen++] = 0x00u;
    (void)HAL_UART_Transmit(&huart3, s_cobs_tx, (uint16_t)clen, 100u);
}

static void handle_frame(const uint8_t *raw, size_t nbytes) {
    if (nbytes < sizeof(ccr_v4_hdr_t) + 2u) {
        return;
    }
    uint16_t rx_crc = (uint16_t)raw[nbytes - 2u] | ((uint16_t)raw[nbytes - 1u] << 8);
    uint16_t calc_crc = ccr_v4_crc16_ccitt(raw, nbytes - 2u);
    if (rx_crc != calc_crc) {
        s_crc_err_count++;
        return;
    }

    ccr_v4_hdr_t hdr;
    memcpy(&hdr, raw, sizeof(hdr));
    if (hdr.magic != CCR_V4_MAGIC || hdr.version != CCR_V4_VERSION) {
        s_crc_err_count++;
        return;
    }
    if (sizeof(hdr) + (size_t)hdr.payload_len + 2u != nbytes) {
        s_crc_err_count++;
        return;
    }

    const uint8_t *pl = raw + sizeof(hdr);
    uint64_t t_rx_us = t1_uptime_us();

    if (hdr.msg_type == CCR_V4_MSG_HELLO_REQ) {
        if (hdr.payload_len != sizeof(ccr_v4_hello_req_t)) {
            return;
        }
        ccr_v4_hello_rsp_t rsp;
        memset(&rsp, 0, sizeof(rsp));
        rsp.protocol_version = CCR_V4_VERSION;
        rsp.target_id = CCR_V4_TGT_T1_STM32H5;
        rsp.precision = CCR_V4_PREC_FLOAT32;
        rsp.arm_mode = (uint8_t)s_ctrl_v4.zero_residual;
        memcpy(rsp.binary_sha256, s_binary_sha256, 32u);
        memcpy(rsp.weights_sha256, ccr_weights_f32_sha256, 32u);
        size_t clen = strlen(CCR_GIT_COMMIT_STR);
        if (clen > 8u) clen = 8u;
        memcpy(rsp.git_commit, CCR_GIT_COMMIT_STR, clen);
        size_t idlen = strlen(CCR_COMPILER_ID_STR);
        if (idlen > 24u) idlen = 24u;
        memcpy(rsp.compiler_id, CCR_COMPILER_ID_STR, idlen);
        rsp.build_flags_crc32 = 0x54314D33u; /* 'T1M3' */
        rsp.clock_hz = HAL_RCC_GetSysClockFreq();
        rsp.uptime_us = t1_uptime_us();
        send_cobs_frame(CCR_V4_MSG_HELLO_RSP, hdr.seq, 0u, &rsp, (uint16_t)sizeof(rsp));
    } else if (hdr.msg_type == CCR_V4_MSG_HEARTBEAT) {
        if (hdr.payload_len != sizeof(ccr_v4_heartbeat_t)) {
            return;
        }
        ccr_v4_heartbeat_t hb;
        memcpy(&hb, pl, sizeof(hb));
        hb.t2_tgt_rx_us = t_rx_us;
        hb.t3_tgt_tx_us = t1_uptime_us();
        send_cobs_frame(CCR_V4_MSG_HEARTBEAT, hdr.seq, 0u, &hb, (uint16_t)sizeof(hb));
    } else if (hdr.msg_type == CCR_V4_MSG_CFG_RESET) {
        if (hdr.payload_len != sizeof(ccr_v4_config_reset_t)) {
            return;
        }
        ccr_v4_config_reset_t cfg;
        memcpy(&cfg, pl, sizeof(cfg));
        ccr_v4_init(&s_ctrl_v4, cfg.zero_residual ? 1u : 0u, 0u);
        ccr_v4_reset(&s_ctrl_v4, cfg.q_init, cfg.omega_init, u64_us_to_f32_s(cfg.t0_us));
        memset(&s_last_good_cmd, 0, sizeof(s_last_good_cmd));
        s_has_last_cmd = 0u;
        s_has_seq = 0u;
        s_run_mode = cfg.run_mode;
        s_consec_miss = 0u;
        s_in_safe_hold = 0u;
        GPIOG->BSRR = ((uint32_t)GPIO_PIN_4 << 16); /* clear LD3 */

        ccr_v4_ack_t ack;
        memset(&ack, 0, sizeof(ack));
        ack.seed = cfg.seed;
        ack.status = 0u;
        ack.zero_residual = cfg.zero_residual ? 1u : 0u;
        ack.run_mode = cfg.run_mode;
        ack.target_time_us = t1_uptime_us();
        send_cobs_frame(CCR_V4_MSG_CFG_ACK, hdr.seq, 0u, &ack, (uint16_t)sizeof(ack));
    } else if (hdr.msg_type == CCR_V4_MSG_SENSOR) {
        if (hdr.payload_len != sizeof(ccr_v4_sensor_frame_t)) {
            return;
        }
        if (s_has_seq && hdr.seq <= s_last_seq) {
            return; /* Drop stale/duplicate sequence packet */
        }
        s_last_seq = hdr.seq;
        s_has_seq = 1u;
        s_consec_miss = 0u;
        s_in_safe_hold = 0u;
        GPIOG->BSRR = ((uint32_t)GPIO_PIN_4 << 16);

        ccr_v4_sensor_frame_t f;
        memcpy(&f, pl, sizeof(f));

        ccr_meas_v4_t m;
        memset(&m, 0, sizeof(m));
        m.time_s = u64_us_to_f32_s(f.sim_time_us);
        m.dt_s = (float)f.dt_us * 1e-6f;
        m.valid_mask = (uint32_t)f.valid_flags;
        m.st_age_s = (float)f.st_age_ms * 1e-3f;
        memcpy(m.st_q_ib, f.q_st_meas, sizeof(m.st_q_ib));
        memcpy(m.gyro_rad_s, f.omega_gyro_meas, sizeof(m.gyro_rad_s));
        memcpy(m.mag_body_t, f.mag_body_meas, sizeof(m.mag_body_t));
        memcpy(m.rw_speed_rad_s, f.rw_speed_meas, sizeof(m.rw_speed_rad_s));
        memcpy(m.ref_q_ir, f.q_ref, sizeof(m.ref_q_ir));
        memcpy(m.ref_omega_r, f.omega_ref, sizeof(m.ref_omega_r));

        ccr_v4_step_out_t sout;
        memset(&sout, 0, sizeof(sout));
        GPIOA->BSRR = GPIO_PIN_5;
        ccr_v4_step(&s_ctrl_v4, &m, &sout);
        GPIOA->BSRR = ((uint32_t)GPIO_PIN_5 << 16);

        s_last_good_cmd = sout.cmd;
        s_has_last_cmd = 1u;

        uint8_t pair_pl[sizeof(ccr_v4_actuator_frame_t) + sizeof(ccr_v4_telemetry_t)];
        ccr_v4_actuator_frame_t act;
        ccr_v4_telemetry_t tel;
        memset(&act, 0, sizeof(act));
        memset(&tel, 0, sizeof(tel));

        act.seq_ack = hdr.seq;
        act.target_rx_us = t_rx_us;
        act.step_cycles_or_ns = sout.block_time[8];
        memcpy(act.rw_torque_cmd, sout.cmd.rw_torque_cmd_nm, sizeof(act.rw_torque_cmd));
        memcpy(act.mtq_dipole_cmd, sout.cmd.mtq_dipole_cmd_am2, sizeof(act.mtq_dipole_cmd));
        memcpy(act.tau_rl_gated, sout.cmd.tau_rl_gated_nm, sizeof(act.tau_rl_gated));
        memcpy(act.tau_allocated, sout.cmd.tau_allocated_nm, sizeof(act.tau_allocated));
        act.sup_mode = sout.cmd.mode;
        act.infeasible_latch = sout.cmd.authority_infeasible;
        act.rl_enabled = sout.cmd.rl_enabled;
        act.status_flags = sout.cmd.status_flags;
        act.crc_err_count = s_crc_err_count;
        act.missed_steps = s_missed_steps;

        memcpy(tel.tau_request, sout.cmd.tau_request_nm, sizeof(tel.tau_request));
        tel.rho = sout.cmd.rho;
        tel.alpha = sout.cmd.alpha;
        tel.gamma_obs = sout.cmd.gamma_obs;
        tel.cap_conf = sout.cmd.cap_conf;
        memcpy(tel.g_hat, sout.g_hat, sizeof(tel.g_hat));
        memcpy(tel.b_hat, sout.b_hat, sizeof(tel.b_hat));
        memcpy(tel.block_time, sout.block_time, sizeof(tel.block_time));
        tel.stack_hwm_bytes = t1_stack_hwm_bytes();
        tel.fault_or_throttle_flags = 0u;
        tel.temp_deci_c = 0;

        act.target_tx_us = t1_uptime_us();
        memcpy(pair_pl, &act, sizeof(act));
        memcpy(pair_pl + sizeof(act), &tel, sizeof(tel));

        uint16_t rflags = CCR_V4_FLAG_STEP_RESP_PAIR |
                          (s_ctrl_v4.zero_residual ? CCR_V4_FLAG_ZERO_RES : 0u);
        send_cobs_frame(CCR_V4_MSG_ACTUATOR, hdr.seq, rflags, pair_pl, (uint16_t)sizeof(pair_pl));
    }
}

int main(void) {
    HAL_Init();
    SystemClock_Config();
    (void)HAL_ICACHE_Enable();
    dwt_init();

    GPIO_Init();
    TIM2_TIM6_Init();
    USART3_DMA_Init();
    IWDG_Init();

    /* Compute boot-time SHA-256 of flash binary [0x08000000, __flash_image_end__) */
    uint32_t img_len = (uint32_t)(&__flash_image_end__ - (const uint8_t *)0x08000000u);
    ccr_v4_sha256_ctx_t sha_ctx;
    ccr_v4_sha256_init(&sha_ctx);
    ccr_v4_sha256_update(&sha_ctx, (const uint8_t *)0x08000000u, (size_t)img_len);
    ccr_v4_sha256_final(&sha_ctx, s_binary_sha256);

    ccr_v4_init(&s_ctrl_v4, 0u, 0u);
    uint8_t led_div = 0u;

    while (1) {
        HAL_IWDG_Refresh(&hiwdg);

        uint32_t uisr = USART3->ISR;
        if ((uisr & (USART_ISR_ORE | USART_ISR_FE | USART_ISR_NE | USART_ISR_PE)) != 0u) {
            USART3->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF | USART_ICR_PECF;
            s_crc_err_count++;
        }

        uint32_t rem = __HAL_DMA_GET_COUNTER(&hdma_usart3_rx) & 0xFFFFu;
        if (rem > 0u && rem <= DMA_RX_BUF_SIZE) {
            uint16_t dma_pos = (uint16_t)(DMA_RX_BUF_SIZE - rem);
            while (s_dma_last_pos != dma_pos) {
                uint8_t b = s_dma_rx_buf[s_dma_last_pos];
                s_dma_last_pos = (uint16_t)((s_dma_last_pos + 1u) % DMA_RX_BUF_SIZE);
                if (b == 0x00u) {
                    if (s_cobs_len > 0u) {
                        size_t raw_len = ccr_cobs_decode(s_cobs_pkt, s_cobs_len, s_raw_rx, sizeof(s_raw_rx));
                        s_cobs_len = 0u;
                        if (raw_len > 0u) {
                            handle_frame(s_raw_rx, raw_len);
                        } else {
                            s_crc_err_count++;
                        }
                    }
                } else {
                    if (s_cobs_len < sizeof(s_cobs_pkt)) {
                        s_cobs_pkt[s_cobs_len++] = b;
                    } else {
                        s_cobs_len = 0u;
                        s_crc_err_count++;
                    }
                }
            }
        }

        if (g_step_5hz_flag) {
            g_step_5hz_flag = 0u;
            if (++led_div >= 2u) {
                led_div = 0u;
                HAL_GPIO_TogglePin(GPIOB, GPIO_PIN_0);
            }
            if (s_run_mode == CCR_V4_RUN_MODE_RT && s_has_seq) {
                if (s_consec_miss < 65535u) {
                    s_consec_miss++;
                }
                if (s_consec_miss > (CCR_V4_N_MISS_SAFE + 1u)) {
                    s_missed_steps++;
                    s_in_safe_hold = 1u;
                    GPIOG->BSRR = GPIO_PIN_4;
                }
            }
        }
    }
}
