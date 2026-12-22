# opencplc/lint/graph.py

"""
Call graph of a build, from the `.ci` files `-fcallgraph-info=su` leaves beside the objects.

gcc writes them after inlining, so the graph is the code that runs,
with the frame each function takes.
A function local to its file is titled `path:name`, so two of one name stay apart,
and gcc titles a `weak` function the same way: `settle_weak` gives it back its global name.
"""

import re
from dataclasses import dataclass, field
from xaeian import FILE

TITLE = re.compile(r'graph: \{ title: "([^"]+)"')
NODE = re.compile(r'node: \{ title: "([^"]+)" label: "([^"]*)"')
# A call gcc makes itself has no label, as into `name.part.0` split off a function
EDGE = re.compile(r'edge: \{ sourcename: "([^"]+)" targetname: "([^"]+)"(?: label: "([^"]*)")?')
FRAME = re.compile(r"(\d+) bytes \(([\w,]+)\)")

@dataclass
class Function:
  """A function the build compiled: where it starts and the stack frame it takes."""
  name: str
  path: str
  line: int
  frame: int|None # bytes, `None` for a frame that grows at run time

@dataclass
class Graph:
  """Compiled functions by title, and the calls of each: callee and the place of the call."""
  functions: dict[str, Function] = field(default_factory=dict)
  calls: dict[str, list[tuple[str, str]]] = field(default_factory=dict)

  def title(self, name:str, path:str) -> str:
    """Title of `name` seen from the file `path`: its own static function, else the global one."""
    local = f"{path}:{name}"
    return local if local in self.functions else name

def place(text:str) -> tuple[str, int, int]:
  """Path, line and column of a `path:line:col`, the drive of a Windows path kept in the path."""
  path, line, col = text.rsplit(":", 2)
  return path, int(line), int(col)

def read(text:str, graph:Graph) -> str:
  """One `.ci` into `graph`, returning the source it describes; a declaration alone is skipped."""
  source = ""
  for line in text.splitlines():
    if node := NODE.match(line):
      parts = node[2].split("\\n")
      frame = FRAME.match(parts[2]) if len(parts) > 2 else None
      if not frame: continue
      path, number, _ = place(parts[1])
      # `dynamic,bounded` gives its upper bound, a plain `dynamic` none
      size = None if frame[2] == "dynamic" else int(frame[1])
      graph.functions[node[1]] = Function(parts[0], path, number, size)
    elif edge := EDGE.match(line):
      caller, callee, site = edge.groups()
      if site is None: # gcc describes a function before its calls
        fn = graph.functions[caller]
        site = f"{fn.path}:{fn.line}:1"
      graph.calls.setdefault(caller, []).append((callee, site))
    elif title := TITLE.match(line):
      source = title[1]
  return source

def load_graph(paths:list[str]) -> tuple[Graph, list[str]]:
  """Graph of the `.ci` files `paths`, and the source each of them describes, in their order."""
  graph = Graph()
  return graph, [read(FILE.load(path), graph) for path in paths]

def drop_unlinked(graph:Graph, symbols:set[str]):
  """
  Functions the linker left out of the image, gone from `graph`: code no part of the program.

  `--gc-sections` drops what nothing references, a thread start compiled out by `#if` included,
  while a function called through a pointer is referenced, so it stays.
  A clone such as `name.constprop.0` counts by the name before its first dot.
  """
  linked = {symbol.split(".")[0] for symbol in symbols}
  for title in [t for t, fn in graph.functions.items() if fn.name.split(".")[0] not in linked]:
    del graph.functions[title]
    graph.calls.pop(title, None)

def settle_weak(graph:Graph, weak:set[str]):
  """
  Titles of `weak` definitions back under their global name.

  A strong definition elsewhere wins, so the weak one leaves the graph,
  and every call to either reaches the one the linker keeps.
  """
  for title in weak & graph.functions.keys():
    name = title.rsplit(":", 1)[1]
    calls = graph.calls.pop(title, [])
    if name in graph.functions:
      del graph.functions[title]
    else:
      graph.functions[name] = graph.functions.pop(title)
      graph.calls[name] = calls
    for callees in graph.calls.values():
      callees[:] = [(name if callee == title else callee, site) for callee, site in callees]
