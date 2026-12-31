# How the Alpha rules were found

Old Alpha programs expect Windows to behave in an exact way. Some of these rules were never written down in any document that we know. This page says how axp98 learned them. It also says what we cannot prove.

axp98 is Copyright (C) 2026 by Eugene Flanagin. This page has the same licence as axp98: GNU LGPL, version 2.1 or later.

Written on 30 December 2026, last changed on 31 December 2026.

## In short

- Most rules come from public documents, from Wine and from other free projects.
- **21 rules first came from reading the machine code** of Windows and of old Windows programs, copies in the project owner's collection.
- **The first version of the code was not written by somebody who had never seen such code.** Its writer had read original machine code three times, and had used notes about more of it.
- The code for these 21 rules was then thrown away and **written again by others**, who were given a description of the facts and not the machine code.
- The reading, the writing and the checking described here were done by **AI agents**: copies of an AI model that work with tools on the project owner's PC. The project owner directs the project.
- We found no copied Microsoft code. **That is not proof that there is none.** No lawyer has looked at any of this.

## What a "rule" is

A rule is a fact that a program depends on. Two examples:

- "The compiler's helper function for copying memory gets the length in the second argument and the source in the third."
- "While a `__try` block is active, its address is stored at this place on the stack."

If Wine does it in another way, the program crashes or calculates wrong results. A rule says *what* must happen. It does not say how Microsoft's code does it.

**Machine code** is the form of a program that the processor carries out. It can be read with a tool that shows each instruction as text. Microsoft's source code is something else. We do not have the source code of Windows. A disc of Microsoft's compiler in the project owner's collection contains the source code of its C library. In the records we found only that files there were listed by name, and that programs compared our files with them and printed numbers. We found no sign that an agent read them.

## Where the rules came from

On 30 December 2026 one AI agent checked the origin of the Alpha part that belongs to Wine. It had not written any of that code. It counted 72 rules:

| Source | Rules |
|---|---:|
| Public documents | 24 |
| Wine | 10 |
| Other free projects | 3 |
| A header file that Microsoft published with its compiler | 1 |
| Counting and comparing tables in many program files | 3 |
| **Only the machine code of existing programs and libraries** | **31** |

Of these 31 rules, 11 were not needed. They were removed, or replaced by a rule from a public document or by our own choice. One more rule of this kind was added later. That makes the **21 rules** of this page. They are listed [at the end](#the-21-rules).

The most important public documents are the *Windows NT for Alpha Systems Calling Standard* (Microsoft), the *Alpha Architecture Reference Manual* (Compaq) and the *Tru64 UNIX Calling Standard* (Compaq, later Hewlett-Packard). [CREDITS.md](../CREDITS.md) lists all documents and projects.

## Who had read machine code

**The studies.** AI agents studied the original files and wrote notes about what they found. The notes describe machine code in detail. To find their way, the studies also used the names in Microsoft's symbol files. Symbol files are made for finding errors and contain the names of functions.

**The first writer.** Another AI agent wrote the first version of the code, mostly from these notes. We searched the record of its work to the end. It shows that this agent also read original machine code itself, three times on one day:

| | What it read | Why | What it wrote afterwards |
|---|---|---|---|
| 1 | the instructions in front of some function calls, in four files of Windows NT 4 and Windows 2000 | to learn how the arguments are passed | two of the 21 rules: `sincos` with `__rsqrt`, and `NdrClientCall2` |
| 2 | parts of the C library of Windows NT 4: helpers for division, and functions for exceptions | our library and the original gave different results in a test | two test programs, and one statement in the exception code. The calling standard asks for the same thing as this statement. |
| 3 | parts of one small original program | a drawing looked different | nothing |

Later on the same day, a program of this agent went through one more original library, `mpr.dll` for Intel processors, and printed how many arguments its functions have. The agent saw only the names and the numbers. This was for 12 network functions that are not among the 21 rules. All these numbers are also in public header files, which the source code now names.

Agents that tested the result read a few instructions of the small program in row 3 as well, to find out why it draws two lines too long. They wrote none of the code described here.

So the first version was **not** made in a "clean room". That is a way of working in which the people who read the original and the people who write the new code are strictly kept apart.

A few comments in the first public version of our Alpha engine (`alpha/include/axp.h` and `alpha/src/fp.c`) also came from reading Microsoft's C library. Where the Alpha manual has the same fact, the comments now name the manual. The others were not needed and are gone. The older versions of these files stay visible in the history of this repository. We have not checked in the same way what the writers of the engine had read.

## How the 21 rules were written again

The work was split among separate AI agents:

1. **The describer** had read the old code and the notes. It wrote a description that contains only facts: names, arguments, registers, results, numbers and the layout of data. Every fact has a mark for its source. The description has no list of instructions, no program text and no internal names of Microsoft. The old code was taken out of the source tree that the writers got.
2. **A checker** compared the description with its sources before anybody used it. It corrected it, and removed places that said too much about how existing code works inside.
3. **Two writers** wrote the new code, each a different part. They were told not to open the old code, the notes, the original files, listings of machine code or Microsoft's C library. They were also told that the record of their work would be checked.
4. **A tester** built everything and ran the tests. It reported faults as behaviour ("this call gives this wrong result") and not as code. The writers then corrected them.

While the description was written and checked, we also looked for public sources again. For four of the 21 rules we found one.

## How this was checked

**The records of the two writers.** Every command of an AI agent and its result are recorded. We searched all records of both writers for forbidden places and for text that looks like machine code of original files. Result:

- We found no sign that an original file, the old code or one of the old notes was opened. The writers used the tool that shows machine code as text only for files that they had built themselves.
- **One rule was broken once:** a writer listed the names of the files in the tester's folder, before it had read that it must not. It opened none of them.
- **The separation had one gap.** After the first round of writing, the tester put some original program files into a folder that the writers could reach. In the second round one writer saw the names of the folders there. It opened none of the original files.
- A second agent, which had not written any of the code, searched the same records and came to the same result. Most of the thoughts of the writers are not recorded, so nobody can check those.

**Tests.** On 30 and 31 December 2026 Wine was built again from the patches in this repository, and on 31 December the tests were run with this final code. All 17 groups of tests under Wine passed. The tests in this table have to do with the 21 rules:

| Test | Checks | Result |
|---|---:|---|
| Exceptions, stack unwinding, `setjmp` (`rules.c`) | 375 | all passed |
| C++ exceptions (`cxxeh.c`) | 46 | all passed |
| C library, results compared with known numbers and with an original library (`crtcmp.c`) | 2,593 | all passed |
| Helper functions of the compiler; most of the calls were also made to an original library | 12,056,117 | all passed |
| Leaving `__try` blocks and all kinds of `longjmp` | 2,679 | all passed |
| Error numbers of processor traps | 365 | all passed |
| Calls through `NdrClientCall2` | 44 | all passed |
| More calls of this kind, with old and rare forms | 81 | all passed |

The first three tests are in this repository, the others are not. "Compared with an original library" means that we *ran* the library and looked at its results. It does not mean that we read it.

One of the 17 groups, `input`, failed at first: its script typed before the first window was there. The script now waits longer. Nothing in Wine was changed for this.

The same tests had also been run when the writers had finished. All 17 groups passed then too, and the numbers in the table were the same except for these:

- 11 of the 81 calls in the last row failed. The faults were in other files of Wine that were not part of this work. They have been repaired since, see [What was changed after the checks](#what-was-changed-after-the-checks).
- The test of the helper functions made 12,188,345 checks. It also counts every register that a helper changes, and some helpers were changed later and now use fewer registers.
- For the error numbers of processor traps we have a record of 109 of the 365 checks from that time.

**Comparison of the new text with the old text.** A program compared the words of each new file with the old version, without the licence text at the top. 100 % would mean the same text. These are the numbers of the final files.

| File | Alike |
|---|---:|
| `rpcrt4/compiler_alpha.c` | 22 % |
| `winecrt0/alpha.c` | 24 % |
| `ntdll/compiler_alpha.c` | 40 % |
| `wow64axp/trapcodes.c` | 45 % |
| `msvcrt/compiler_alpha_math.c` | 49 % |
| `msvcrt/compiler_alpha.c` | 57 % |
| `kernel32/compiler_alpha.c` | 82 % |
| `kernelbase/compiler_alpha.c` | 84 % |

The last two files are very alike. Each contains one short function that saves six registers, calls another function and loads the six registers again. There are few ways to write that. The same is true for a few very short functions, for lists of registers and for tables of error numbers in the other files. The high numbers do not show that a writer saw the old text, and the low numbers do not prove that none did.

**Comparison of the new code with Windows.** A program compared our finished machine code with three original libraries of Windows NT 4 (`ntdll`, `msvcrt` and `crtdll`). It printed only numbers.

- Other Wine functions, which have nothing to do with this work, have up to 6 equal instructions in a row with some place in these libraries by chance. Our new functions stay within this number, with two exceptions.
- The two exceptions have 15 and 8 equal instructions in a row. They load and save registers for `longjmp` and `setjmp`, in the order of a fixed table. Another order would be unusual.
- **One likeness had no such reason, and we removed it.** The helpers for bit fields began with five calculations in the same order as in the original and in our old code. Only one register was different. The records show that the writer wrote them itself and had not seen the other two. They have been written in another way since, with three calculations instead of five. Compared without looking at the registers, these helpers now have at most 4 equal instructions in a row with the originals. Other Wine functions have up to 10 by chance.
- One of the eight files, `trapcodes.c`, is code for the PC and could not be compared in this way. `rpcrt4`, `kernel32` and `kernelbase` were compared with these three libraries, but not with the originals of the same name.

**The first check after the work.** An agent that had written none of the code checked the origin of the eight files again. It found no sign that text or code was taken over. Where the new and the old files are nearly the same, the rule itself leaves no other way. Where there was a choice, the new code is different, except for the five calculations named above. For example, divisions, copying of memory and the RPC calls now work in another way than before. It also compared our text with 951 of Microsoft's header and library source files, by program. Apart from the licence text, only lines that name header files and one row of numbers were the same. It could not compare our code with the Alpha code of Linux and of the GNU C library.

**The second check.** Another agent checked the Alpha code for Wine that was *not* written again, and the CPU module with its tests. This included the last 21 changes, which are newer than the count of the 72 rules.

- It found no copied text or code. Our functions there have at most 5 equal instructions in a row with the three original libraries. The exceptions are places that save all registers in the order of a fixed table.
- The 11 rules that were not needed are gone from the code. One comment and one test number were left over from two of them. Both have been changed.
- It found one more thing that rested on machine code only: the arguments of the 12 network functions named above.
- The licence texts and the names of the authors agreed with [CREDITS.md](../CREDITS.md).

**The code review.** One more agent looked for faults and not for the origin. It read the eight files and wrote its own tests, with more than 1.5 million checks. It found no fault that a correct program can meet, and made three remarks:

- One function that compares strings read a little further than its description said. It could fail if a string has no end. This has been changed.
- A description promised too much: the helpers for bit fields write whole groups of 8 bytes and can undo a change that another thread makes at the same moment. The description now says so.
- The helpers for memory do not notice a negative length and then overwrite memory. Correct programs do not do that. This has not been changed.

## What was changed after the checks

- The helpers for bit fields and the comparison of strings, as described above. The new version was compared with a simple model of what it must do: 664,841 cases in each of four runs, all right. This ran in our engine without Wine.
- Four faults in Wine's own code for calls between programs (RPC) were repaired by another agent. One of them is in Wine for all processors, the others only matter on Alpha. The 81 calls that had 11 failures now all pass, and so do the 44 others and 22 new ones. No program that was built with Microsoft's RPC compiler has been tested.
- `widl`, Wine's own RPC compiler, now marks small numbers without a sign as such for Alpha, because one of these repairs needs it.
- Comments: more public sources are named, and more authors of Wine.

**After these changes all tests in the table above were run again, with Wine built from the patches in this repository. All passed.**

A program searched the records of the two agents that made the changes to the helpers and to the RPC calls. It found no call that opened an original file, an old version of the code or one of the old notes, and no result that looks like original machine code. Nobody has read these records in full.

## What is not proven

Please read this part as carefully as the rest.

- **The facts still come from machine code.** The rewriting separates the text of our code from the original. It does not change how the facts were found the first time.
- **Whether that reading was allowed** depends on the licence of the Windows copies and on the law of each country. We cannot answer this. No lawyer was asked.
- **All agents are copies of the same AI model.** They worked separately and did not see each other's work, but they are not different people with different knowledge. We do not know everything that the model saw when it was trained. Nobody can rule out that it knew something about Windows from there.
- **The writers could see the rest of our Wine changes**, for example the files that call the new functions, their comments and the tests. The first writer had made those. The description itself was made by an agent that knew the old code.
- **Only the code for the 21 rules was written again.** The other Alpha code for Wine is still by the first writer. This includes the main part of the exception code, the bridge between Wine and our engine, and most tests. By its own account it follows public documents, Wine, counted tables and our own choices, and the second check agrees with that. A few places in it use one of the 21 rules, for example a line that sets the extra number of rule C6 to 0. They were not written again.
- **The search of the records has limits.** It finds what was opened with a tool, and text that looks like machine code. It can miss something.
- **A comparison can find copied code. It cannot prove that there is none.**
- **No test has run on a real Alpha computer with Windows NT.**

This page is a report about our own work. It is not a certificate and not legal advice.

## What is not in axp98

- no program, library, symbol file or source code from Microsoft, and no part of one;
- no listing of machine code from Microsoft's files;
- none of the old notes, and not the first version of the code for the 21 rules.

You need your own copy of the programs that you want to run.

Wine is not involved in this work and has not checked it. A Wine developer [has said](https://list.winehq.org/hyperkitty/list/wine-gitlab@list.winehq.org/message/TOHK6X7DFYNLD6BBD5WI3Z2OSRDSZMLN/) that Wine's rules do not allow code written by AI, so we do not offer these changes to Wine.

## The 21 rules

The letters and numbers are the names that the rules have in our lists. "Public source" means a source that anyone can read. Where it is in **bold** type, the new code follows this source and no longer needs what was read from machine code.

| Rule | What it is about | Public source |
|---|---|---|
| U11 | `RtlVirtualUnwind` returns two addresses of a stack frame. Which one comes first | none for the order; both values are in the calling standard |
| C1 | the data that a function with a `__try` block keeps on the stack | none |
| C3 | registers in which the filter of an `__except` block gets its values | none |
| C5 | registers and result of a `__finally` block | none |
| C6 | the extra number that Windows passes along when it unwinds the stack | none for the number; the rest is in the calling standard |
| C7 | arguments and result of `_OtsLocalFinallyUnwind` | none |
| J3 | the kinds of saved positions that `longjmp` knows, and what it does with each | none for the numbers; the layout is in a published header, the unwinding in the calling standard. One kind is uncertain |
| J4 | arguments of `_Otssetjmp3`, and the registers that it may change | none |
| X4 | registers in which a C++ `catch` block gets the address of its function's data | one register: nt31toolchain; the second: none |
| X6 | arguments of `__CxxEHGoto`, which leaves a `catch` block | none |
| X7 | which `try` block counts as active while a `catch` block runs | **nt31toolchain** |
| H3 | registers that the `_Ots` helper functions may change | the principle: test-windows-dec-alpha-builds; the exact list: none |
| H5 | what happens when a division gives a number that is too large | **calling standard and Microsoft's assembler manual**, used instead of what Windows does |
| H6 | arguments of the helpers for memory and strings | most: test-windows-dec-alpha-builds. Copying and two comparisons: none |
| H7 | arguments and results of `_OtsMoveMinimum` | none |
| H8 | arguments of the helpers for bit fields | none |
| H9 | `sincos` returns two numbers; which one is in which register. Also `__rsqrt` | none, but a test with an original library confirms it |
| H10 | error numbers of the traps that a program raises itself | **a published header and the Tru64 calling standard**; for two numbers the calling standard of Windows NT |
| H11 | which error counts when a calculation has several at once | none for the order |
| R1 | how a program passes its arguments to `NdrClientCall2` | **published C files made by Microsoft's MIDL compiler, and published headers** |
| G1 | `GetProcAddress` and `LoadLibraryA` keep six floating point registers | none. This rule is uncertain: no program is known that fails without it |

## Corrections

If you see a mistake here, or know a public source for one of these rules, please open an [issue](https://github.com/eugenesflanagin-spec/axp98/issues). Please do not send Microsoft's code or listings of it.
