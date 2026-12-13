// SPDX-License-Identifier: GPL-3.0-or-later
// Inventor V0.4. LCD timing and initialization from DigitalArtifex/powerspec-ultra-klipper.
#include <string.h>
#include <stdio.h>
#include "main.h"
#include "driver.h"
#include "grbl/system.h"
#define LCD_CMD (*(volatile uint16_t *)0x60000000)
#define LCD_DATA (*(volatile uint16_t *)0x60020000)

static void
lcd_range(uint8_t reg, uint16_t first, uint16_t last)
{
    LCD_CMD = reg;
    LCD_DATA = first >> 8;
    LCD_DATA = first & 0xff;
    LCD_DATA = last >> 8;
    LCD_DATA = last & 0xff;
}

// Inventor 1.9 panel settings, in factory write order.
static const struct {
    uint8_t command, count, data[16];
} panel_init[] = {
    {0xe0, 15, {0x00, 0x0e, 0x15, 0x06, 0x13, 0x09, 0x3a, 0xac, 0x4f, 0x05, 0x0d, 0x0b, 0x33, 0x3b, 0x0f}},
    {0xe1, 15, {0x00, 0x0e, 0x16, 0x05, 0x13, 0x08, 0x3b, 0x9a, 0x50, 0x0a, 0x13, 0x0f, 0x31, 0x36, 0x0f}},
    {0xc0, 2, {0x10, 0x10}},
    {0xc1, 1, {0x44}},
    {0xc5, 3, {0x00, 0x10, 0x80}},
    {0x36, 1, {0x68}},
    {0x3a, 1, {0x55}},
    {0x21, 0, {0}},
    {0xb0, 1, {0x00}},
    {0xb1, 1, {0xb0}},
    {0xb4, 1, {0x02}},
    {0xb6, 2, {0x02, 0x22}},
    {0xb7, 1, {0xc6}},
    {0xbe, 2, {0x00, 0x04}},
    {0xe9, 1, {0x00}},
    {0xf7, 4, {0xa9, 0x51, 0x2c, 0x82}},
};


static const uint16_t palette[] = {
0x10a3, 0x2146, 0x320a, 0x530d, 0x7c52, 0xadb7, 0xd6fc, 0xffff, 0x2b0, 0x2c58, 0x665d, 0x45f2, 0x866a, 0xf5ea, 0xeb29, 0xa41a
};

static void setup_panel(void)
{
    __HAL_RCC_GPIOG_CLK_ENABLE();
    __HAL_RCC_GPIOD_CLK_ENABLE();
    __HAL_RCC_GPIOE_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();
    RCC->AHB3ENR |= RCC_AHB3ENR_FSMCEN;
    (void)RCC->AHB3ENR;
    FSMC_Bank1->BTCR[0] = FSMC_BCR1_MWID_0 | FSMC_BCR1_WREN;
    FSMC_Bank1->BTCR[1] = 15 | (15<<4) | (24<<8);
    FSMC_Bank1->BTCR[0] |= FSMC_BCR1_MBKEN;
    GPIO_InitTypeDef pin = {.Mode=GPIO_MODE_AF_PP, .Speed=GPIO_SPEED_FREQ_VERY_HIGH,
        .Alternate=12, .Pin=0xCFB3}; // PD0,1,4,5,7,8-11,14,15
    HAL_GPIO_Init(GPIOD, &pin);
    pin.Pin = 0xFF80;
    HAL_GPIO_Init(GPIOE, &pin);
    GPIOG->BSRR = GPIO_PIN_9;
    pin.Mode = GPIO_MODE_OUTPUT_PP;
    pin.Pin = GPIO_PIN_9 | GPIO_PIN_11;
    HAL_GPIO_Init(GPIOG, &pin);
    pin.Pin = GPIO_PIN_13;
    HAL_GPIO_Init(GPIOD, &pin);
    // The Inventor ADS1118 shares PA5/6/7 with the XPT2046. Keep its
    // active-low CS deasserted before driving the clock or sampling MISO.
    GPIOA->BSRR = GPIO_PIN_4;
    pin.Pin = GPIO_PIN_4;
    HAL_GPIO_Init(GPIOA, &pin);
    GPIOA->BSRR = (GPIO_PIN_5 | GPIO_PIN_7) << 16;
    pin.Pin = GPIO_PIN_5 | GPIO_PIN_7;
    HAL_GPIO_Init(GPIOA, &pin);
    pin.Mode = GPIO_MODE_INPUT;
    pin.Pin = GPIO_PIN_6;
    HAL_GPIO_Init(GPIOA, &pin);
    GPIOD->BSRR = GPIO_PIN_13 << 16;
    HAL_Delay(150);
    GPIOD->BSRR = GPIO_PIN_13;
    HAL_Delay(150);
    LCD_CMD = 0x11;
    HAL_Delay(150);
    for (unsigned i=0; i<sizeof(panel_init)/sizeof(panel_init[0]); i++) {
        LCD_CMD = panel_init[i].command;
        for (unsigned j=0; j<panel_init[i].count; j++) LCD_DATA = panel_init[i].data[j];
    }
    LCD_CMD = 0x11;
    HAL_Delay(150);
    LCD_CMD = 0x21;
    LCD_CMD = 0x29;
    GPIOG->BSRR = GPIO_PIN_11;
}

static void pause_us(void)
{
    uint32_t start = DWT->CYCCNT;
    while ((uint32_t)(DWT->CYCCNT - start) < SystemCoreClock/1000000U) {}
}

static unsigned transfer(unsigned value)
{
    unsigned result = 0;
    for (unsigned mask=128; mask; mask>>=1) {
        GPIOA->BSRR = (value & mask) ? GPIO_PIN_7 : (GPIO_PIN_7 << 16);
        pause_us();
        GPIOA->BSRR = GPIO_PIN_5;
        pause_us();
        result = (result<<1) | !!(GPIOA->IDR & GPIO_PIN_6);
        GPIOA->BSRR = GPIO_PIN_5 << 16;
    }
    return result;
}

static unsigned sample(unsigned cmd)
{
    transfer(cmd);
    unsigned hi = transfer(0);
    return ((hi<<8 | transfer(0)) >> 3) & 4095;
}

static void touch(void)
{
    GPIOG->BSRR = GPIO_PIN_9 << 16;
    pause_us();
    unsigned z = sample(0xb0);
    unsigned x = sample(0xd0);
    unsigned y = sample(0x90);
    unsigned end = sample(0xb0);
    pause_us();
    GPIOG->BSRR = GPIO_PIN_9;
    char line[42];
    unsigned pressure = z==4095 || end==4095 ? 0 : (z<end ? z : end);
    snprintf(line,sizeof(line),"[TOUCH:%u,%u,%u]\r\n",x,y,pressure);
    hal.stream.write(line);
}

// Tile numbers 000..95F. A solid tile has one colour, a bitmap has 64.
static status_code_t display(sys_state_t state, char *args)
{
    if (!args) return Status_InvalidStatement;
    if (!strcmp(args,"T")) { touch(); return Status_OK; }
    unsigned n = strlen(args);
    if (!n || n>222) return Status_InvalidStatement;
    for (unsigned i=0; i<n; i++) {
        char c = args[i];
        if (c>='0' && c<='9') args[i]=c-'0';
        else if (c>='A' && c<='F') args[i]=c-'A'+10;
        else return Status_InvalidStatement;
    }
    for (unsigned i=0; i<n;) {
        if (n-i<5 || args[i]>1) return Status_InvalidStatement;
        unsigned bitmap=args[i], tile=args[i+1]*256+args[i+2]*16+args[i+3];
        i+=4;
        if (tile>=2400 || (bitmap && n-i<64)) return Status_InvalidStatement;
        unsigned x=(tile%60)*8, y=(tile/60)*8;
        lcd_range(0x2a,x,x+7);
        lcd_range(0x2b,y,y+7);
        LCD_CMD=0x2c;
        for (unsigned j=0; j<64; j++) LCD_DATA=palette[(unsigned)args[i+(bitmap?j:0)]];
        i+=bitmap?64:1;
    }
    return Status_OK;
}

void my_plugin_init(void)
{
    static const sys_command_t entry[] = {
        {"LCD", display, {.allow_blocking=On}, {.str="PowerSpec panel"}}
    };
    static sys_commands_t list = {.n_commands=1, .commands=entry};
    setup_panel();
    system_register_commands(&list);
}
