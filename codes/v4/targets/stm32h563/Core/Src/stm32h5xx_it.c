/* Cortex-M33 exception and peripheral IRQ handlers for CCR V4 T1. */
#include "main.h"

void NMI_Handler(void) {
    GPIOG->BSRR = GPIO_PIN_4;
    while (1) {
    }
}

void HardFault_Handler(void) {
    GPIOG->BSRR = GPIO_PIN_4;
    while (1) {
    }
}

void MemManage_Handler(void) {
    GPIOG->BSRR = GPIO_PIN_4;
    while (1) {
    }
}

void BusFault_Handler(void) {
    GPIOG->BSRR = GPIO_PIN_4;
    while (1) {
    }
}

void UsageFault_Handler(void) {
    GPIOG->BSRR = GPIO_PIN_4;
    while (1) {
    }
}

void SVC_Handler(void) {
}

void DebugMon_Handler(void) {
}

void PendSV_Handler(void) {
}

void SysTick_Handler(void) {
    HAL_IncTick();
}

void GPDMA1_Channel0_IRQHandler(void) {
    HAL_DMA_IRQHandler(&hdma_usart3_rx);
}

void USART3_IRQHandler(void) {
    HAL_UART_IRQHandler(&huart3);
}

void TIM2_IRQHandler(void) {
    HAL_TIM_IRQHandler(&htim2);
}

void TIM6_IRQHandler(void) {
    HAL_TIM_IRQHandler(&htim6);
}
