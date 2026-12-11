// SPDX-License-Identifier: GPL-3.0-or-later
#include "stm32f4xx_hal.h"
#include <stdbool.h>

static void configure_output(GPIO_TypeDef *port, uint16_t pins, GPIO_PinState level, uint32_t mode)
{
    HAL_GPIO_WritePin(port, pins, level);
    GPIO_InitTypeDef config = {
        .Pin = pins, .Mode = mode, .Speed = GPIO_SPEED_FREQ_LOW,
        .Pull = mode == GPIO_MODE_OUTPUT_OD ? GPIO_PULLUP : GPIO_NOPULL
    };
    HAL_GPIO_Init(port, &config);
}

static void edge(GPIO_TypeDef *port, uint16_t pin, bool release)
{
    HAL_GPIO_WritePin(port, pin, release ? GPIO_PIN_SET : GPIO_PIN_RESET);
    uint32_t start = DWT->CYCCNT;
    while ((uint32_t)(DWT->CYCCNT - start) < SystemCoreClock / 100000U) {}
}

// Each potentiometer has a private data wire and shares PF12.
static bool send_byte(GPIO_TypeDef *port, uint16_t pin, uint8_t value)
{
    for (unsigned mask = 0x80; mask; mask >>= 1) {
        edge(port, pin, value & mask);
        edge(GPIOF, GPIO_PIN_12, true);
        edge(GPIOF, GPIO_PIN_12, false);
    }
    edge(port, pin, true);
    edge(GPIOF, GPIO_PIN_12, true);
    bool ack = HAL_GPIO_ReadPin(GPIOF, GPIO_PIN_12) == GPIO_PIN_SET &&
               HAL_GPIO_ReadPin(port, pin) == GPIO_PIN_RESET;
    edge(GPIOF, GPIO_PIN_12, false);
    return ack;
}

static bool set_current(GPIO_TypeDef *port, uint16_t pin, uint8_t wiper)
{
    configure_output(port, pin, GPIO_PIN_SET, GPIO_MODE_OUTPUT_OD);
    HAL_Delay(1);
    if (!HAL_GPIO_ReadPin(port, pin) || !HAL_GPIO_ReadPin(GPIOF, GPIO_PIN_12))
        return false;
    edge(port, pin, false);
    edge(GPIOF, GPIO_PIN_12, false);
    bool ok = send_byte(port, pin, 0x2f << 1) && send_byte(port, pin, wiper);
    edge(port, pin, false);
    edge(GPIOF, GPIO_PIN_12, true);
    edge(port, pin, true);
    return ok && HAL_GPIO_ReadPin(port, pin);
}

void powerspec_init(void)
{
    // Keep the retired left cooling fan inactive until PWM takes ownership.
    configure_output(GPIOF, GPIO_PIN_6, GPIO_PIN_RESET, GPIO_MODE_OUTPUT_PP);
    // Hold all five active-low driver enables off during current setup.
    configure_output(GPIOB, GPIO_PIN_6, GPIO_PIN_SET, GPIO_MODE_OUTPUT_PP);
    configure_output(GPIOE, GPIO_PIN_0, GPIO_PIN_SET, GPIO_MODE_OUTPUT_PP);
    configure_output(GPIOF, GPIO_PIN_4 | GPIO_PIN_9, GPIO_PIN_SET, GPIO_MODE_OUTPUT_PP);
    configure_output(GPIOC, GPIO_PIN_3, GPIO_PIN_SET, GPIO_MODE_OUTPUT_PP);
    configure_output(GPIOA, GPIO_PIN_1 | GPIO_PIN_2 | GPIO_PIN_3, GPIO_PIN_RESET, GPIO_MODE_OUTPUT_PP);

    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    configure_output(GPIOF, GPIO_PIN_12, GPIO_PIN_SET, GPIO_MODE_OUTPUT_OD);
    HAL_Delay(25);
    while (!set_current(GPIOB, GPIO_PIN_5, 96) ||
           !set_current(GPIOB, GPIO_PIN_9, 96) ||
           !set_current(GPIOF, GPIO_PIN_0, 42)) {
        // Withhold grblHAL startup until every driver current has been acknowledged.
        HAL_Delay(1000);
    }
}
