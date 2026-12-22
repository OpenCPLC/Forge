# tests/test_lint_build.py

"""The rules of Forge on what `arm-none-eabi-gcc` really writes: graph, map, symbols and image."""

import os
import pytest
from xaeian import DIR, FILE, PATH, YAML, file_context, grey
from xaeian.cmd import run, which
from opencplc.lint.command import forge_check, stack_line
from opencplc.lint.rules import Stack
from opencplc.utils import tools

ARM_BIN = tools.bin_dir("arm-gcc")
GCC = which("arm-none-eabi-gcc", f"{ARM_BIN}/arm-none-eabi-gcc")
MCU = ["-mcpu=cortex-m4", "-mthumb"]

VRTS_H = """#ifndef VRTS_H_
#define VRTS_H_
#define stack(name, size) static unsigned int name[size]
#define thread(fn, stack_name) vrts_thread(&fn, stack_name)
void let(void);
void delay(unsigned int ms);
void sleep(unsigned int ms);
void vrts_thread(void (*fn)(void), unsigned int *stack);
void run_suite(void (*suite)(void));
void run_case(void (*fn)(void));
#endif
"""
VRTS_C = """#include "vrts.h"
volatile unsigned int ticks;
void let(void) { ticks++; }
void delay(unsigned int ms) { while(ms--) let(); }
void sleep(unsigned int ms) { while(ms--) ticks++; }
void vrts_thread(void (*fn)(void), unsigned int *stack) { if(stack) fn(); }
void run_suite(void (*suite)(void)) { suite(); }
void run_case(void (*fn)(void)) { fn(); }
__attribute__((weak)) void TIM2_IRQHandler(void) { ticks = 0; }
__attribute__((weak)) void USART2_IRQHandler(void) { delay(1); }
"""
MAIN_C = """#include <vrts.h>
stack(stack_loop, 64);
static void loop(void)
{
  while(1) sleep(10);
}
void TIM2_IRQHandler(void) { let(); }
static void walk(unsigned int depth) { if(depth) walk(depth - 1); let(); }
static void suite(void) { run_case(let); }
#if 0
  thread(off, stack_off);
#endif
int main(void)
{
  walk(2);
  run_suite(suite);
  thread(loop, stack_loop);
  return 0;
}
"""
ROLES = {
  "yield": ["let", "delay"], "hold": ["sleep"],
  "heap": {"any": ["heap_new", "heap_clear"], "new": "heap_new", "clear": "heap_clear"},
  "thread": "vrts_thread",
  "irq": {"handler": ["IRQHandler", "_Handler"], "start": ["IRQ_Enable*"], "field": ["Callback"]},
  "frame": {"cortex-m4": 17},
  "log": ["_LOG_*"], "panic": ["panic"], "status": "status_t", "load": ["*_Load"],
}

@pytest.fixture()
def built(tmp_path, monkeypatch):
  """A Core and a project compiled as a chip build compiles them, linked with a map."""
  monkeypatch.setenv("PATH", ARM_BIN + os.pathsep + os.environ.get("PATH", ""))
  root = PATH.normalize(str(tmp_path)) # with `/`, as make passes paths
  FILE.save(f"{root}/core/vrts.h", VRTS_H)
  FILE.save(f"{root}/core/vrts.c", VRTS_C)
  YAML.save(f"{root}/core/lint.yaml", {"roles": ROLES})
  FILE.save(f"{root}/project/main.c", MAIN_C)
  objects = []
  for tree, source in (("opencplc", "core/vrts.c"), ("project", "project/main.c")):
    target = f"{root}/build/{tree}/{PATH.stem(source)}.o"
    DIR.ensure(target, is_file=True)
    run([GCC, *MCU, "-Og", "-c", "-MMD", "-MP", "-fcallgraph-info=su", f"-I{root}/core",
      f"{root}/{source}", "-o", target], check=True)
    objects.append(target)
  run([GCC, *MCU, "-nostdlib", "-nostartfiles", "-Wl,-e,main", f"-Wl,-Map={root}/build/app.map",
    *objects, "-o", f"{root}/build/app.elf"], check=True)
  with file_context(root_path=root):
    yield f"{root}/build/app.elf"

@pytest.mark.skipif(GCC is None, reason="arm-none-eabi-gcc required")
def rules_read_what_gcc_writes(built):
  check = forge_check(built, "core", "project", "cortex-m4")
  assert "irq-yield" in check.ran and any(path.endswith("project/main.c") for path in check.texts)
  assert sorted((f.rule, f.path, f.function) for f in check.found) == [
    ("irq-yield", "core/vrts.c", "USART2_IRQHandler"), # weak, and no other definition
    ("irq-yield", "project/main.c", "TIM2_IRQHandler"), # strong, the weak one gives way
    ("recursion", "project/main.c", "walk"),
    ("thread-hold", "project/main.c", "loop"),
  ]
  assert [(s.thread, s.frame, s.size) for s in check.stacks] == [("loop", 68, 256)]
  assert "/ 256B" in stack_line(check.stacks[0]) and not check.stacks[0].over
  # `loop` runs in a thread, `main` before them, the handlers in interrupts.
  # A static function is keyed by its file.
  assert {"project/main.c:loop", "main"} <= check.thread
  assert {"TIM2_IRQHandler", "let"} <= check.irq

@pytest.mark.skipif(GCC is None, reason="arm-none-eabi-gcc required")
def a_function_given_to_the_module_it_calls_is_no_recursion(built):
  # `suite` calls `run_case`, and only a guess says `run_case` may call it back
  check = forge_check(built, "core", "project", "cortex-m4")
  assert "project/main.c:suite" in check.thread
  assert [f.function for f in check.found if f.rule == "recursion"] == ["walk"]

@pytest.mark.skipif(GCC is None, reason="arm-none-eabi-gcc required")
def a_thread_shows_the_limit_its_margin_gives_and_a_misspelled_one_stands_out(built):
  FILE.save("project/lint.yaml", "stack-margin: {loop: 40, lop: 10}\n")
  check = forge_check(built, "core", "project", "cortex-m4")
  assert check.stacks[0].limit == 60 and check.stray == ["lop"]

def a_thread_over_its_limit_shows_its_percent_against_that_limit():
  # 200B of 256B is 78.1%, which rounds up, so a thread over 75% never reads as one at it
  over, fits = Stack("loop", 180, 20, 256, 25), Stack("loop", 100, 20, 256, 25)
  assert over.over and "79%" in stack_line(over) and "> 75%" in stack_line(over)
  assert not fits.over and stack_line(fits).endswith(grey("(47%)"))
