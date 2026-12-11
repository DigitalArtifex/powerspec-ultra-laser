CC := arm-none-eabi-gcc
USB := Middlewares/ST/STM32_USB_Device_Library
HAL := Drivers/STM32F4xx_HAL_Driver
DEVICE := Drivers/CMSIS/Device/ST/STM32F4xx
INCLUDES := . Inc boards $(HAL)/Inc Drivers/CMSIS/Include $(DEVICE)/Include \
 USB_DEVICE/App USB_DEVICE/Target $(USB)/Core/Inc $(USB)/Class/CDC/Inc
CPU := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
FLAGS := $(CPU) -std=gnu11 -Os -ffunction-sections -fdata-sections -MMD -MP \
 -DSTM32F407xx -DUSE_HAL_DRIVER -DHSE_VALUE=8000000U -include powerspec.h $(addprefix -I,$(INCLUDES))
MODULES := cortex dma dma_ex flash flash_ex gpio pcd pcd_ex pwr pwr_ex rcc rcc_ex tim tim_ex uart rtc rtc_ex
SOURCES := $(wildcard Src/*.c grbl/*.c USB_DEVICE/*/*.c $(USB)/Core/Src/*.c) \
 $(USB)/Class/CDC/Src/usbd_cdc.c $(HAL)/Src/stm32f4xx_hal.c $(HAL)/Src/stm32f4xx_ll_usb.c \
 $(addprefix $(HAL)/Src/stm32f4xx_hal_,$(addsuffix .c,$(MODULES)))
ifeq ($(FAN2_BENCH),1)
OUT := build/fan2
FLAGS += -DPOWERSPEC_FAN2_BENCH=1
TARGET := $(OUT)/powerspec-v0.6.1-fan2
else
OUT := build
TARGET := $(OUT)/powerspec-v0.1
endif
OBJECTS := $(patsubst %.c,$(OUT)/%.o,$(SOURCES))
LINKER := STM32F407VGTX_FLASH.ld

$(TARGET).bin: $(TARGET).elf
	arm-none-eabi-objcopy -O binary $< $@
	arm-none-eabi-size $<

$(TARGET).elf: $(OBJECTS) StartupF407/startup_stm32f407vgtx.s $(LINKER)
	$(CC) $(CPU) -T$(LINKER) -Wl,--gc-sections,-Map=$@.map -o $@ $(filter-out %.ld,$^) -lm -lc -lnosys

$(OUT)/%.o: %.c Makefile
	@mkdir -p $(@D)
	@$(CC) $(FLAGS) -c $< -o $@

-include $(OBJECTS:.o=.d)

.PHONY: fan2
fan2:
	$(MAKE) FAN2_BENCH=1
