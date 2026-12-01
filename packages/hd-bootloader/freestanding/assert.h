// hyprdebian EFI bootloader: the <assert.h> of tinf/tinflate.c.
//
// The bootloader has no C library, so this directory stands in for its
// headers when the Makefile compiles tinflate.c for UEFI. The asserts of
// tinflate.c only check its own tables, never the data it inflates, so they
// are left out, as with NDEBUG.

#pragma once

#define assert(expression) ((void)0)
