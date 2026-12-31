/* axp98 - CPU module for Wine's WoW64: status codes of the traps
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later. */
#ifndef AXP98_TRAPCODES_H
#define AXP98_TRAPCODES_H

/* the status for the reason code of a GENTRAP, or STATUS_INSTRUCTION_MISALIGNMENT if it has none of its own */
NTSTATUS gentrap_status( INT reason );
/* the status for an arithmetic trap; summary has the bits AXP_EXC_... */
NTSTATUS arithmetic_status( UINT summary );

#endif
