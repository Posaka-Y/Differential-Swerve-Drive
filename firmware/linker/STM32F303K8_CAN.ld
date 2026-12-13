ENTRY(Reset_Handler)
MEMORY
{
    /* STM32F303K8: 64KB Flash, 12KB system SRAM; CCM is unused. */
    FLASH (rx) : ORIGIN = __image_base, LENGTH = 8K
    RAM (xrw) : ORIGIN = 0x20000000, LENGTH = 12K
}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS
{
    .isr_vector : { KEEP(*(.isr_vector)) } > FLASH
    .update_marker ORIGIN(FLASH)+0x200 : { KEEP(*(.update_marker)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    .ARM.exidx : { *(.ARM.exidx*) } > FLASH
    .diagnostic (NOLOAD) : {
        _sbss = .; KEEP(*(.diagnostic)) KEEP(*(.diagnostic.*))
    } > RAM
    .bss (NOLOAD) : {
        *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .;
    } > RAM
    _sidata = LOADADDR(.data);
    .data : { _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
    /DISCARD/ : { *(.note.GNU-stack) }
}
ASSERT(_edata + 1024 <= _estack, "RAM overflow")
ASSERT(__image_base == 0x08000000 || SIZEOF(.update_marker) == 16, "missing LED marker")
