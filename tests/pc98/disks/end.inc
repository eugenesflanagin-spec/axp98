; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
%if ($ - $$) > SIZE
%error "the program is larger than one track"
%endif
    times SIZE - ($ - $$) db 0
