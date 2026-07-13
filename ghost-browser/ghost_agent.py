#!/usr/bin/env python3
"""
Ghost Agent — Manus-level browser agent that drives your REAL logged-in Chrome.

- Attaches over CDP to the Chrome you already have open (persistent, stays open, real sessions
  => not bot-detected). Never opens/closes throwaway tabs.
- LLM-driven: you give it a plain-English goal, it decides the clicks/scrolls/typing itself,
  so it survives LinkedIn's obfuscated selectors (no more chasing class names).
- Human-paced: moves and pauses like a person; fast where safe.
- Safety rule (real brand account): it will NOT click a final Submit / Post / Send / Apply-confirm.
  It fills everything and STOPS for your click. Override per-task with allow_submit=True.

Usage:
    python ghost_agent.py "scroll my LinkedIn feed and summarise the top 3 posts"
    python ghost_agent.py "open Jobs, search Solution Consultant remote India, list the top 5"
"""
import os
import sys
import asyncio
from dotenv import load_dotenv

load_dotenv(override=True)

from browser_use import Agent, Browser
from browser_use.llm.openai.chat import ChatOpenAI

CDP_URL = os.environ.get("GHOST_CDP_URL", "http://localhost:9222")
MODEL = os.environ.get("GHOST_MODEL", "gpt-5.4-mini")

SAFETY = (
    "SAFETY RULES (this is the user's real brand account):\n"
    "- Move like a human: scroll in small steps, pause briefly between actions, don't spam clicks.\n"
    "- You MAY read, scroll, navigate, search, open posts, and TYPE into comment/message/application fields.\n"
    "- You must NOT click a final irreversible public action — 'Post', 'Send', 'Submit application', "
    "'Submit', 'Publish', 'Connect', or a reaction on more than 3 posts in one run — UNLESS the task "
    "explicitly says ALLOW_SUBMIT. Instead, fill everything, then STOP and report what is ready for the "
    "user to click.\n"
    "- If you typed a comment or message, leave it drafted in the box and report it — do not send it.\n"
)


async def run(task: str, allow_submit: bool = False):
    llm = ChatOpenAI(model=MODEL)                      # actions/decisions (fast)
    read_llm = ChatOpenAI(model=os.environ.get("GHOST_READ_MODEL", "gpt-5.4"))  # accurate page reading
    browser = Browser(cdp_url=CDP_URL)  # attach to the real, already-open Chrome
    extra = SAFETY
    if allow_submit:
        extra += "\nALLOW_SUBMIT is set for this task: you may complete the final action the user asked for.\n"
    agent = Agent(
        task=task,
        llm=llm,
        page_extraction_llm=read_llm,  # stronger model reads the page => accurate summaries
        browser=browser,
        use_vision=True,          # see the page like a human -> immune to class-name changes
        extend_system_message=extra,
        max_actions_per_step=3,   # small, deliberate steps (human-like, not a burst)
        max_failures=3,
    )
    result = await agent.run(max_steps=25)
    print("\n=== GHOST AGENT DONE ===")
    try:
        print(result.final_result() or "(no text result)")
    except Exception:
        print(result)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage: python ghost_agent.py "your task"  [--allow-submit]')
        sys.exit(1)
    allow = "--allow-submit" in sys.argv
    task = " ".join(a for a in sys.argv[1:] if a != "--allow-submit")
    asyncio.run(run(task, allow_submit=allow))
