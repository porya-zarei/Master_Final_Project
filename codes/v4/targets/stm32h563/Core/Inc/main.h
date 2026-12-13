/* Main application header for CCR V4 T1 (NUCLEO-H563ZI). */
#ifndef CCR_V4_T1_MAIN_H
#define CCR_V4_T1_MAIN_H

#include "stm32h5xx_hal.h"
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

extern UART_HandleTypeDef huart3;
extern DMA_HandleTypeDef hdma_usart3_rx;
extern TIM_HandleTypeDef htim2;
extern TIM_HandleTypeDef htim6;
extern IWDG_HandleTypeDef hiwdg;

extern volatile uint32_t g_tim2_high;
extern volatile uint8_t g_step_5hz_flag;

uint32_t t1_dwt_now(void);
void Error_Handler(void);

#ifdef __cplusplus
}
#endif

#endif /* CCR_V4_T1_MAIN_H */
