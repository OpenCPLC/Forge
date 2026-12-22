# opencplc/lint/values.py

"""
Rules on types and proven values: switches leaving values unhandled,
statuses and `static` variables nobody reads, `float` math a `double` constant drags along,
shared variables, loops that keep the core, threads that spoil or stop each other.

Each reads the whole application at once.
An enum is closed when every place a value of another type enters it is proven inside its set,
so a `switch` naming each enumerator handles every value it gets, without `default`.
A variable an interrupt writes and a thread reads has to be `volatile`.
A loop of a thread hands the core over on every way round it.
"""

from dataclasses import dataclass
from xaeian import PATH
from .finding import Finding
from .dump import (
  Unit, Switch, Entry, Values, Ignored, Unread, Access, Literal, Loop, Split, covers,
)
from .rules import RULES

@dataclass
class Program:
  """Facts of every unit of a build, each place once."""
  enums: dict[str, frozenset[int]]
  switches: list[Switch]
  entries: list[Entry]
  arguments: dict[tuple[str, int], list[Values]]  # values each argument of a function gets
  ignored: list[Ignored]
  unread: list[Unread]
  accesses: list[Access]
  calls: dict[str, set[str]]                      # functions each one calls, by `local_key`
  literals: list[Literal]
  loops: list[Loop]
  ways: dict[str, set[frozenset[str]]]            # what each one calls on each way through it
  writers: set[str]                               # functions writing what outlives their call
  splits: list[Split]
  taken: set[tuple[str, str]]                     # as in `Unit`, functions by `local_key`
  kept: dict[str, set[str]]                       # variables each one keeps the address of
  steps: set[tuple[str, str, frozenset]]          # as in `Unit`, by `local_key`

def merge(units:list[Unit]) -> Program:
  """One program of `units`; a header seen by many units gives its facts once."""
  enums, switches, entries, arguments, ignored, accesses = {}, {}, {}, {}, {}, {}
  unread, calls, literals, loops, ways, writers = {}, {}, {}, {}, {}, set()
  splits, taken, kept, steps = {}, set(), {}, set()
  for unit in units:
    enums |= unit.enums
    switches |= {(s.path, s.line): s for s in unit.switches}
    entries |= {(e.path, e.line, e.enum, e.kind, e.member): e for e in unit.entries}
    for arg in unit.arguments: arguments.setdefault((arg.callee, arg.index), []).append(arg.values)
    ignored |= {(i.path, i.line): i for i in unit.ignored}
    unread |= dict.fromkeys(unit.unread)
    accesses |= dict.fromkeys(unit.accesses)
    for caller, callee in unit.calls:
      calls.setdefault(local_key(caller), set()).add(local_key(callee))
    literals |= {(l.path, l.line, l.column): l for l in unit.literals}
    loops |= dict.fromkeys(unit.loops)
    ways |= {local_key(key): local_ways(through) for key, through in unit.ways.items()}
    writers |= set(map(local_key, unit.writers))
    splits |= dict.fromkeys(unit.splits)
    taken |= {(key, local_key(function)) for key, function in unit.taken}
    for holder, key in unit.kept: kept.setdefault(holder, set()).add(key)
    steps |= {(local_key(caller), local_key(what), behind) for caller, what, behind in unit.steps}
  return Program(enums, list(switches.values()), list(entries.values()), arguments,
    list(ignored.values()), list(unread), list(accesses), calls, list(literals.values()),
    list(loops), ways, writers, list(splits), taken, kept, steps)

def local_key(key:str) -> str:
  """Function key with its path as `PATH.local` gives it, so a dump and a call graph agree."""
  path, _, name = key.rpartition(":")
  return f"{PATH.local(path)}:{name}" if path else name

def name_of(key:str) -> str:
  """Name a function or variable key ends with, its path left out."""
  return key.rpartition(":")[2]

def local_ways(ways:frozenset[frozenset[str]]) -> set[frozenset[str]]:
  """Ways through code with their calls as `local_key` gives them."""
  return {frozenset(map(local_key, way)) for way in ways}

def where(path:str, line:int) -> str:
  """Place of a finding as a compiler prints it, `path:line`."""
  return f"{PATH.local(path)}:{line}"

#-------------------------------------------------------------------------------------------- Enums

def proven(entry:Entry, program:Program) -> bool:
  """
  Every value `entry` lets in belongs to its enum.

  A parameter passed straight on is proven by every call passing a proven value, one level up.
  Raw bytes, or a union member beside the enum, are proven by a comparison of the field
  later in the same function, when the value they bring is not proven already.
  """
  allowed = program.enums.get(entry.enum, frozenset())
  if entry.checked or entry.values.within(allowed): return True
  passed = program.arguments.get(entry.param, []) if entry.param else []
  return bool(passed) and all(values.within(allowed) for values in passed)

def openings(program:Program, vouched=lambda entry: False) -> dict[str, Entry]:
  """
  First place, in file order, where each open enum takes a value no proof covers.

  `vouched` takes an entry an exception names, a check the code makes where no proof reaches,
  so a project answers for its own entry even when the `switch` lies in Core.
  """
  found = {}
  for entry in sorted(program.entries, key=lambda e: (e.path, e.line)):
    if entry.enum in found or proven(entry, program) or vouched(entry): continue
    found[entry.enum] = entry
  return found

def opening_text(entry:Entry) -> str:
  """How an enum opens, for a message."""
  place = where(entry.path, entry.line)
  if entry.kind == "memory":
    into = f"{entry.source}.{entry.member}" if entry.member else entry.source
    return f"takes raw bytes into `{into}` at {place}"
  if entry.kind == "initial": return f"starts as `0` in `{entry.source}` at {place}"
  if entry.kind == "union":
    return f"takes `{entry.source}` written beside `{entry.member}` in a union at {place}"
  if entry.kind == "arithmetic": return f"is counted on by arithmetic at {place}"
  return f"takes `{entry.source}` unchecked at {place}"

def at(switch:Switch, rule:str, message:str) -> Finding:
  """Finding at `switch`, named by the function it stands in for an exception."""
  return Finding(rule, PATH.local(switch.path), switch.line, 1, message, switch.function,
    RULES[rule].refs)

def check_switches(program:Program, vouched=lambda entry: False) -> list[Finding]:
  """
  A `switch` without `default` that may get a value no `case` names: every value needs handling.

  Over an integer the cases cover what its type allows, `uint8_t` from 0 to 255,
  or what cppcheck proved, `raw & 3` from 0 to 3.
  Over a closed enum they name each enumerator, while an open enum may bring any value.
  """
  opened, found = openings(program, vouched), []
  for switch in sorted(program.switches, key=lambda s: (s.path, s.line)):
    if switch.has_default or switch.values.within(switch.cases): continue
    if switch.enum in opened:
      message = (f"`switch` over `{switch.enum}` has no `default`, "
        f"while `{switch.enum}` {opening_text(opened[switch.enum])}")
    elif switch.enum:
      missing = len(program.enums.get(switch.enum, frozenset()) - switch.cases)
      if not missing: continue
      message = (f"`switch` over `{switch.enum}` has no `case` for {missing} of its values "
        "and no `default`")
    else:
      message = (f"`switch` over `{switch.source}` has no `default`, "
        "while its cases leave values out")
    found.append(at(switch, "switch-default", message))
  return found

#------------------------------------------------------------------------------------------- Status

def check_status(program:Program, status:str) -> list[Finding]:
  """Each call whose `status` nobody reads: a failure there goes unnoticed."""
  return [Finding("status-used", PATH.local(i.path), i.line, 1,
    f"`{status}` of `{name_of(i.callee)}` is never read", i.function,
    RULES["status-used"].refs) for i in program.ignored if i.returns == status]

#------------------------------------------------------------------------------------------- Unread

def check_unread(program:Program) -> list[Finding]:
  """Each `static` variable the code writes and never reads: a flag nobody checks, a dead count."""
  return [Finding("static-unread", PATH.local(u.path), u.line, 1,
    f"`{u.name}` is written and never read", u.name, RULES["static-unread"].refs)
    for u in program.unread]

#-------------------------------------------------------------------------------------------- Float

def check_literals(program:Program) -> list[Finding]:
  """Each `float` operand a `double` constant takes to `double` math, slower on every chip."""
  return [Finding("float-literal", PATH.local(l.path), l.line, l.column,
    f"`{l.text}` without `f` takes `float` math to `double`", l.function,
    RULES["float-literal"].refs) for l in program.literals]

#----------------------------------------------------------------------------------------- Volatile

def inlined(context:set[str], calls:dict[str, set[str]], graphed:set[str]) -> set[str]:
  """
  `context` with the functions gcc inlined into its own, which the call graph never shows.

  The source still calls them, so a callee missing from `graphed` runs where its caller runs.
  """
  found, queue = set(context), list(context)
  while queue:
    for callee in calls.get(queue.pop(), ()):
      if callee in found or callee in graphed: continue
      found.add(callee)
      queue.append(callee)
  return found

def check_volatile(
  program:Program, irq:set[str], thread:set[str],
  graphed:set[str] = frozenset(),
) -> list[Finding]:
  """
  A variable an interrupt writes and a thread polls, declared without `volatile`.

  `irq` and `thread` are `local_key` function keys of each context, from the call graph,
  and `graphed` every function it holds: one gcc inlined away joins the context of its caller.
  A function running in both counts for both.
  Polling is the one read `volatile` saves: a loop with no barrier may keep the value
  in a register and never see the interrupt change it.
  A read once per call, or with a call into another unit between turns, reloads anyway,
  so a value handed over by a flag or a ring index needs no `volatile` of its own.
  A write in a thread wants exclusion, which `volatile` does not give, and a read guarded
  by masked interrupts or a pointer to `volatile` is fresh.
  """
  irq, thread = inlined(irq, program.calls, graphed), inlined(thread, program.calls, graphed)
  by_key = {}
  for access in program.accesses: by_key.setdefault(access.key, []).append(access)
  found = []
  for accesses in by_key.values():
    if any(a.volatile for a in accesses): continue
    writer = next((a for a in accesses if a.write and local_key(a.function) in irq), None)
    reader = next((a for a in accesses
      if a.read and a.polled and not a.guarded and local_key(a.function) in thread), None)
    if writer is None or reader is None: continue
    first = min(accesses, key=lambda a: (a.path, a.line))
    found.append(Finding("irq-volatile", PATH.local(first.path), first.line, 1,
      f"`{first.name}` written by interrupt `{name_of(writer.function)}` "
      f"is polled by thread `{name_of(reader.function)}` "
      "in a loop with no barrier, and is not `volatile`", first.name, RULES["irq-volatile"].refs))
  return found

#-------------------------------------------------------------------------------------------- Loops

def callers(calls:dict[str, set[str]], targets:set[str]) -> set[str]:
  """`targets` with the functions that call them, at any depth."""
  found = set(targets)
  while more := {key for key, callees in calls.items() if callees & found} - found: found |= more
  return found

def releasing(ways:dict[str, set[frozenset[str]]], yields:set[str]) -> set[str]:
  """`yields` with the functions that hand the core over whichever way they go."""
  found = set(yields)
  free = lambda through: through and all(way & found for way in through)
  while more := {key for key, through in ways.items() if free(through)} - found: found |= more
  return found

def check_loops(
  program:Program, yields:set[str],
  started:set[str], graphed:set[str],
  project_dir:str,
) -> list[Finding]:
  """
  A loop of the project that can keep the core: a way round it calls nothing of `yields`.

  An endless loop counts, and a wait for something from outside, a flag or a register.
  A call that writes may end the wait, as in `while(BUFF_Pop(&buff, NULL));`,
  and so may code no source shows, called through a pointer or given one.
  `started` holds `local_key` keys of functions threads run, `graphed` of all in the call graph:
  one gcc inlined away runs where its caller does.
  """
  started = inlined(started, program.calls, graphed)
  free = releasing(program.ways, yields)
  writers = callers(program.calls, program.writers)
  found = {}
  for loop in program.loops:
    path, function, ways = PATH.local(loop.path), local_key(loop.function), local_ways(loop.ways)
    if function not in started or not PATH.is_under(path, project_dir): continue
    if all(way & free for way in ways): continue
    unknown = set(map(local_key, loop.given)) - program.ways.keys()
    if not loop.endless and (unknown or any(way & writers for way in ways)): continue
    found[path, loop.line] = Finding("thread-loop", path, loop.line, 1,
      "loop can go round without handing the core over", name_of(function),
      RULES["thread-loop"].refs)
  return list(found.values())

#------------------------------------------------------------------------------------------ Threads

def check_splits(
  program:Program, yields:set[str],
  runs:dict[str, set[str]], graphed:set[str],
  project_dir:str,
) -> list[Finding]:
  """
  A thread of the project writes shared data in parts and may hand the core over in between,
  while another thread takes the same data whole, some parts new and some old.

  `runs` holds the functions of each thread as `check_loops` takes them, `yields` what hands over.
  """
  runs = {thread: inlined(keys, program.calls, graphed) for thread, keys in runs.items()}
  yields = callers(program.calls, yields)
  found = {}
  for split in sorted(program.splits, key=lambda s: (s.path, s.line, s.key)):
    path, function, call = PATH.local(split.path), local_key(split.function), local_key(split.call)
    if call not in yields or not PATH.is_under(path, project_dir): continue
    holders = callers(program.kept, {split.key}) # with what keeps its address, at any depth
    takers = {taker for key, taker in program.taken if key in holders}
    writing = {thread for thread, keys in runs.items() if function in keys}
    for thread, keys in runs.items():
      if not writing - {thread} or not takers & keys: continue
      name = name_of(split.key)
      found.setdefault((path, split.line, name), Finding("thread-split", path, split.line, 1,
        f"`{name}` is written in part when `{name_of(call)}` hands the core over, "
        f"and `{name_of(min(takers & keys))}` of thread `{name_of(thread)}` takes it whole",
        name_of(function), RULES["thread-split"].refs))
  return list(found.values())

def check_waits(program:Program, project_dir:str) -> list[Finding]:
  """
  Waits of the project that never end: every write of the flag stands past one of them.

  What runs is found over and over, a step past a wait only when that wait may end,
  until no more waits do.
  A function nobody calls by name runs by itself, a thread or an interrupt.
  A flag nothing here writes changes from outside.
  """
  flags, found = {}, {} # by place: loops of one line, or of a header many units read, are one
  for loop in program.loops:
    if not loop.flags: continue
    flags.setdefault((loop.path, loop.line), set()).update(map(local_key, loop.flags))
  meets = lambda flag, what: covers(flag, what) or covers(what, flag)
  ends = lambda place, reached: any(meets(flag, what) for flag in flags[place] for what in reached)
  done = {what for _, what, _ in program.steps} # every call and write
  roots = {caller for caller, _, _ in program.steps} - done
  stuck, left = None, {place for place in flags if ends(place, done)}
  while left != stuck:
    stuck, reached = left, set(roots)
    free = [(caller, what) for caller, what, behind in program.steps if not behind & stuck]
    while more := {what for caller, what in free if caller in reached} - reached: reached |= more
    left = {place for place in stuck if not ends(place, reached)}
  names = lambda place: ", ".join(f"`{name_of(flag)}`" for flag in sorted(flags[place]))
  for loop in program.loops:
    place, path = (loop.path, loop.line), PATH.local(loop.path)
    if place not in stuck or not PATH.is_under(path, project_dir): continue
    found.setdefault(place, Finding("thread-wait", path, loop.line, 1,
      f"wait never ends, as {names(place)} is written only past waits that never end",
      name_of(loop.function), RULES["thread-wait"].refs))
  return list(found.values())
