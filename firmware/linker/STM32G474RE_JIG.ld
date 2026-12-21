ENTRY(Reset_Handler)
MEMORY {
 FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 506K
 BOOT_ALT (r) : ORIGIN = 0x0807E800, LENGTH = 2K
 BOOT (r) : ORIGIN = 0x0807F000, LENGTH = 2K
 CALIB (r) : ORIGIN = 0x0807F800, LENGTH = 2K
 RAM (xrw) : ORIGIN = 0x20000000, LENGTH = 96K
}
_estack = ORIGIN(RAM)+LENGTH(RAM);
_boot_journal_alt = ORIGIN(BOOT_ALT);
_boot_journal_start = ORIGIN(BOOT);
_calibration_flash_start = ORIGIN(CALIB);
SECTIONS {
 .isr_vector : { . = ALIGN(4);KEEP(*(.isr_vector)) } > FLASH
 .text : { *(.text*) *(.rodata*) KEEP(*(.init)) KEEP(*(.fini)) . = ALIGN(4); } > FLASH
 .ARM.extab : { *(.ARM.extab*) } > FLASH
 .ARM.exidx : { *(.ARM.exidx*) } > FLASH
 _sidata = LOADADDR(.data);
 .data : { . = ALIGN(4); _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
 .diagnostic (NOLOAD) : { . = ALIGN(4); _sbss = .; KEEP(*(.diagnostic)) } > RAM
 .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
 /* Survives a software reset and is never zeroed (central USB DFU request). */
 .noinit (NOLOAD) : { . = ALIGN(4); KEEP(*(.noinit)) . = ALIGN(4); _enoinit = .; } > RAM
 /DISCARD/ : { *(.note.GNU-stack) *(.gnu_debuglink) }
}
ASSERT(_enoinit+2048<=_estack,"RAM overflow")
