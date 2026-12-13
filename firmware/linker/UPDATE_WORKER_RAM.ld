ENTRY(wave_main)
MEMORY {
    RAM (rwx) : ORIGIN = 0x20000000, LENGTH = __ram_bytes
}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
    .vectors ORIGIN(RAM) : { KEEP(*(.vectors)) } > RAM
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > RAM
    .ARM.exidx : { *(.ARM.exidx*) } > RAM
    .data : { *(.data*) . = ALIGN(4); } > RAM
    .bss (NOLOAD) : {
        . = ALIGN(8); _sbss = .; *(.bss*) *(COMMON) . = ALIGN(8); _ebss = .;
    } > RAM
    /DISCARD/ : { *(.note.GNU-stack) }
}
ASSERT(SIZEOF(.vectors)==64, "bad worker vectors")
ASSERT(_ebss + 1024 <= _estack, "SRAM update worker has less than 1 KiB stack")
