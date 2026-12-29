/* Blood can use AVX before main. Tell glibc which processors can start this program.
   lld 18 has no -z x86-64-v3, so give it the ELF note that option would write. */
SECTIONS {
  .note.gnu.property (TYPE = SHT_NOTE) : ALIGN(8) {
    LONG(4) LONG(16) LONG(5) LONG(0x00554e47)  /* NT_GNU_PROPERTY_TYPE_0, "GNU" */
    LONG(0xc0008002) LONG(4) LONG(7) LONG(0)   /* GNU_PROPERTY_X86_ISA_1_NEEDED, baseline | v2 | v3 */
  }
} INSERT AFTER .interp;
