ENTRY(Reset_Handler)
MEMORY {
    FLASH (rx) : ORIGIN = 0x08010000, LENGTH = 64K
    RAM (xrw) : ORIGIN = 0x20000000, LENGTH = 128K
}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
    .isr_vector : { KEEP(*(.isr_vector)) } > FLASH
    .update_marker ORIGIN(FLASH)+0x200 : { KEEP(*(.update_marker)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    .ARM.exidx : { *(.ARM.exidx*) } > FLASH
    .diagnostic (NOLOAD) : { _sbss = .; KEEP(*(.diagnostic)) } > RAM
    .swing_control 0x20000100 (NOLOAD) : { KEEP(*(.swing_control)) } > RAM
    .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
    _sidata = LOADADDR(.data);
    .data : { _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
    /DISCARD/ : { *(.note.GNU-stack) }
}
ASSERT(SIZEOF(.diagnostic) <= 256, "diagnostic overlaps swing control")
ASSERT(_edata + 8192 <= _estack, "RAM stack reserve below 8KiB")
ASSERT(SIZEOF(.update_marker) == 16, "missing ODOM image marker")
