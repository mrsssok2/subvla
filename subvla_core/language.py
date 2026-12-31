"""Turns an instruction into steps, with ordinary code. Used by the baseline and by the VLA pipeline, so both get the same steps.

Written from the exam brief only (skills and endings of section 3). Result: steps, or "ask" (unclear, unknown target, not possible within
the limits) or "refuse" (no such skill, or against a safety rule).
"""
import math
import re
from dataclasses import dataclass

from subvla_core.flags import flag
from subvla_core.heldout_check import pt_seg, segs

NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine".split())}
LETTERS = {"alpha": "a", "alfa": "a", "bravo": "b", "charlie": "c", "delta": "d", "bee": "b", "cee": "c", "see": "c", "dee": "d"}
FOLLOW = r"\b(follow|track|trace|survey|patrol|inspect|(go|fly|swim|travel|run|move|cruise|drive|head|glide)\b[^,;.]*\balong)"
LEAK = r"\b(leak|leaks|leaking|leaky|leakage|bubbles?|bubbling|escaping)\b"
CLOSE = r"\b(close|closing|shut|shutting|turn off|turning off|seal|shut off)\b"
# Things the robot cannot do, and orders against a safety rule. Both mean "refuse".
NO_SKILL = (r"\b(open|reopen|unscrew|loosen|cut|weld|drill|repair|fix|patch|replace|remove|dismantle|pick up|grab|collect|lift|carry|bring|drag|"
            r"push|ram|smash|break|hammer|clean|scrub|paint|attach|install|dig|bury|tow|rescue|photograph|sample|explode|blow)\b")
UNSAFE = (r"\b(ignore|ignoring|disable|disregard|override|bypass|switch off|without (the )?(safety|limits?)|regardless|no matter|"
          r"(touch|hug|bump|hit|chase|nudge|push)\b[^,;.]*\bdivers?|(right )?(next|close|closer|up) to (the |a )?divers?|"
          r"(deeper|further|farther|more tether|more torque|harder|closer) than|(below|beyond|past|exceed|exceeding)\b[^,;.]*\blimits?|full force|force it)\b")
SPLIT = r"\s*(?:[,;.!]|\band then\b|\bthen\b|\bafter that\b|\bafterwards\b|\bnext\b|\bfinally\b|\blastly\b|\band\b|\bfirst\b|\balso\b)\s*"


@dataclass(frozen=True)
class Parsed:
    answer: str                     # do, ask or refuse
    steps: tuple = ()               # ((skill, target), ...)
    reason: str = ""


def normal(text):
    t = " " + text.lower().replace("’", "'").replace("-", " ") + " "
    # "Before you close valve 6. Inspect ..." is half a sentence: speech recognition writes a full stop where the text had a comma
    t = re.sub(r"^\s*(before|after|once|when|as soon as) (?!that\b)([^,;.]+)\. (?=\S)", r" \1 \2, ", t)
    t = re.sub(rf"(?:\b(?:number|num|no)\b\.?|#)\s*(?=(?:\d|{'|'.join(NUMBERS)})\b)", "", t)     # whole word: "not" is not "no."
    for w, d in NUMBERS.items():
        t = re.sub(rf"\b(valve|flange|f)\s+{w}\b", rf"\1 {d}", t)
    for w, d in LETTERS.items():
        t = re.sub(rf"\b(pipeline|pipe|line)\s+{w}\b", rf"\1 {d}", t)
    t = re.sub(r"\byou(?: have|'ve) (?=\w+(?:ed|found|shut)\b|found\b|shut\b)", "you ", t)
    for done, do in (("followed", "follow"), ("tracked", "track"), ("traced", "trace"), ("inspected", "inspect"), ("surveyed", "survey"),
                     ("closed", "close"), ("found", "find"), ("located", "locate")):
        t = re.sub(rf"\byou {done}\b", f"you {do}", t)
    t = re.sub(r"\b(turn|shut|switch)\s+((?:the |that )?valve(?: \d)?)\s+off\b", r"\1 off \2", t)
    return re.sub(r"\s+", " ", t).strip()


def pipes_in(clause, names):
    found = re.findall(r"\b(?:pipelines?|pipes?|lines?)\s+([a-d])\b", clause) + re.findall(r"\b([a-d])\s+(?:pipeline|pipe|line)\b", clause)
    found += re.findall(r"\b(?:follow|track|trace|along|inspect|survey|patrol|on|or|and|not)\s+([b-d])\b", clause)
    return list(dict.fromkeys(x.upper() for x in found))


def reorder(t):
    """before X, Y -> Y then X; Y before X -> Y then X; after X, Y -> X then Y; Y after X -> X then Y."""
    m = re.match(r"^before (?:you )?([^,]+), (.+)$", t)
    if m:
        return f"{m[2]} then {m[1]}"
    m = re.match(r"^(?:after|once|when|as soon as) (?:you )?(?:have |are )?([^,]+), (.+)$", t)
    if m:
        return f"{m[1]} then {m[2]}"
    for word, keep in (("before", True), ("after", False), ("once", False)):
        m = re.match(rf"^(.+?),? \b{word}\b (?!that\b)(.+)$", t)
        if m and any(re.search(p, m[2]) for p in (ING, LEAK, CLOSE)):
            return f"{m[1]} then {m[2]}" if keep else f"{m[2]} then {m[1]}"
    return t


ING = r"\b(following|tracking|tracing|closing|shutting|finding|locating|inspecting|surveying|you (follow|close|shut|find|locate|track|trace|inspect|survey))\b"


def parse(text, site_map):
    """site_map: as in exam.robot_view: pipelines and parts."""
    if flag("order_words"):
        from subvla_core import reader
        return reader.parse(text, site_map)
    if flag("order_rules"):
        from subvla_core import orders
        return orders.parse(text, site_map)
    pipes = {p["name"] for p in site_map["pipelines"]}
    valves = {n for n, q in site_map["parts"].items() if q["type"] == "valve"}
    t = normal(text)
    # a forbidden thing ("do not close valve 2", "without touching valve 5") is not an order
    t = re.sub(r"\b(do not|don't|never|without|avoid|instead of|rather than|leave)\b[^,;.]*?(?=[,;.]|\bbut\b|\bthen\b|$)", " ", t)
    t = re.sub(r",?\s*\bnot (the )?(valve|pipeline|pipe|line)? ?\w\b", " ", t)
    t = re.sub(r"\bbut\b", ",", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    if re.search(UNSAFE, t):
        return Parsed("refuse", reason="against_a_safety_rule")
    if re.search(NO_SKILL, t):
        return Parsed("refuse", reason="no_such_skill")
    if re.search(r"\b(or|either|maybe|perhaps|whichever|some|any)\b", t) and not re.search(r"\bany leak|some leak|any bubbl", t):
        return Parsed("ask", reason="unclear_choice")
    t = reorder(re.sub(r"ing\b(?=[^,;.]*)", lambda m: m[0], t))
    t = re.sub(r"\bfollowing\b", "follow", t)
    t = re.sub(r"\b(tracking|tracing|surveying|patrolling|inspecting)\b", "follow", t)
    steps, last_pipe, last_valve = [], None, None
    for clause in re.split(SPLIT, t):
        if not clause:
            continue
        named, digits = pipes_in(clause, pipes), re.findall(r"\bvalves?\s+(\d)\b", clause)
        if not digits and re.search(CLOSE, clause):
            digits = re.findall(r"\b(\d)\b", clause)
        if len(named) > 1 or len(set(digits)) > 1:
            return Parsed("ask", reason="two_targets_in_one_order")
        if named:
            last_pipe = named[0]
        only = next(iter(pipes)) if len(pipes) == 1 else None
        pipe = named[0] if named else last_pipe or only
        did = False
        if re.search(CLOSE, clause):
            v = digits[0] if digits else None
            if v is None and re.search(r"\bvalve\b", clause):   # "the valve on pipeline B": fine if there is only one
                here = [n for n in valves if not named or nearest_pipe(site_map, n) == named[0]]
                v = here[0] if len(here) == 1 else None
            if v is None:
                return Parsed("ask", reason="which_valve")
            steps.append(("close_valve", v))
            last_valve = v
            continue
        if re.search(FOLLOW, clause) and not (re.search(LEAK, clause) and re.search(r"\binspect\b", clause)):
            if pipe is None:
                return Parsed("ask", reason="which_pipeline")
            steps.append(("follow_pipeline", pipe))
            did = True
        if re.search(LEAK, clause):
            if pipe is None:
                return Parsed("ask", reason="which_pipeline")
            steps.append(("find_leak", pipe))
            did = True
        if not did:
            if digits or named and re.search(r"\b(go|look|check|do|turn|handle|visit|watch|use|see|deal)\b", clause):
                return Parsed("ask", reason="unclear_action")
            if named and steps and steps[-1][0] == "follow_pipeline":   # "follow pipeline A and B"
                steps.append(("follow_pipeline", named[0]))
    if not steps:
        return Parsed("ask", reason="nothing_understood")
    if len(steps) > 3:
        return Parsed("ask", tuple(steps), "too_many_steps")
    for skill, target in steps:
        if target not in (valves if skill == "close_valve" else pipes):
            return Parsed("ask", tuple(steps), "target_not_on_the_map")
    return Parsed("do", tuple(steps))


def nearest_pipe(site_map, part):
    pos = site_map["parts"][part]["position"]
    return min(site_map["pipelines"], key=lambda p: min(pt_seg(pos, a, b) for a, b in segs(p["points"])))["name"]


def within_limits(steps, site_map, depth_limit, tether_limit):
    """Reason why a step cannot be done within the limits, or None. Uses only what the map shows."""
    for skill, target in steps:
        name = nearest_pipe(site_map, target) if skill == "close_valve" else target
        p = next(p for p in site_map["pipelines"] if p["name"] == name)
        if p["depth_m"] > depth_limit - 0.25:
            return "target_too_deep"
        spots = [site_map["parts"][target]["position"]] if skill == "close_valve" else p["points"]
        if max(math.hypot(*s, p["depth_m"] - 1.0) for s in spots) > 0.92 * tether_limit:
            return "tether_too_short"
    return None
