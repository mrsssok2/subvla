"""General rules for reading orders (flag order_rules, off). Same results as language.parse: steps, "ask" or "refuse". Used by the baseline, the hybrid and the VLA alike.

Beyond language.py: one verb for several targets, words that point back ("it", "the same pipe"), a pipeline that follows from the rest of the order, more order words, and contradictions.
Two principles: when in doubt, ask; and nothing that was named may be dropped silently. Written from the brief's grammar and own sentences, not from exam cases.
"""
import re

from subvla_core.language import CLOSE, LEAK, NO_SKILL, NUMBERS, UNSAFE, Parsed, nearest_pipe, normal, pipes_in, reorder

from subvla_core.language import FOLLOW as FOLLOW_1

F, L, V = "follow_pipeline", "find_leak", "close_valve"
FOLLOW = rf"(?:{FOLLOW_1}|\b(?:way|course) along\b|\b(?:full|whole|entire) length of\b|\bfrom (?:one )?end to (?:the other )?end\b)"
PIPE = r"(?:pipeline|pipe|line)"
# Words that change what is asked in a way the robot cannot do or judge: half a job, twice, except ..., at the surface, turning back early
CHANGES = (r"\b(half|halfway|partly|partially|a bit|a little|slightly|almost|nearly|twice|thrice|times|except|unless|if|until you see|surface|turn(?:ing)? (?:around|back)|before you reach|"
           r"until (?!the end|you reach the end|it ends|its end)|first valve|second valve|last valve|nearest|closest|leftmost|rightmost)\b")
# Every word the robot knows. Any other word may change the meaning ("undo", "skip", "with the thrusters off"), so it leads to a question. Numbers and pipeline letters are checked separately.
KNOWN = set("""a an the and or but then after before afterwards next first second third finally last lastly also too as well both each them they its it that this these those there here same which what where whose while when once
i we you your me my us our is are was be been being has have having had do does done did will would should could can must may need needs want wants like let please kindly thanks thank hello hi robot rov ok okay now right
to from of on in at by with for into onto over up down along off out back through around near next beside until end ends start begin starting beginning way whole full entire entirely length complete completely completed fully all
job task tasks step steps mission order work thing part parts one ones number goal
follow following followed track tracking traced tracked trace tracing survey surveying surveyed patrol patrolling inspect inspecting inspected inspection go going goes fly flying swim swimming travel travelling traveling run running move moving
cruise cruising drive head heading glide gliding make take course proceed continue visit pass get come comes coming return reach reached
close closing closed shut shutting turn turning seal sealing find finding found locate locating located look looking search searching check checking examine scan hunt spot identify pinpoint detect discover report reporting tell see show figure
valve valves pipeline pipelines pipe pipes line lines flange flanges leak leaks leaking leaky leakage bubble bubbles bubbling escaping gas source
carefully slowly gently quickly safely thoroughly closely properly finished finish finishing ready again somewhere some any only just straight directly immediately soon possible everything
stay keep hold holding position wait""".split())
FILLER = (r"(?:(?:the|a|too|as|well|please|on|the|way|back|after|it|that|this|there|then|at|in|end|now|afterwards|when|once|you|are|done|finished|ready|also|second|third|next|one|"
          r"carefully|slowly|completely|fully|all|for|me|safely|again)\b\s*)*")
SPLIT = r"\s*(?:[,;.!:]|\band then\b|\bthen\b|\bafter that\b|\bafterwards\b|\bnext\b(?! to)|\bfinally\b|\blastly\b|\band\b|\bfirst\b|\balso\b)\s*"
NOT = (r"\b(?:do not|don't|never|without|avoid(?:ing)?|instead of|rather than|skip|skipping|(?:stay|keep|staying|keeping) (?:away|clear) (?:from|of)|leave|leaving)\b"
       r"[^,;.]*?(?=[,;.]|\bbut\b|\bthen\b|\band (?:follow|find|close|shut|locate|track|inspect|turn off|swim|go)\b|$)")
POINTS = r"\b(it|its|that|this|same|there)\b"                                       # points back to something named before
STAY = r"\b(?:stay(?:ing)? (?:where you are|put|still|here|in place)|remain(?:ing)? (?:where you are|here|in place|still)|(?:hold|holding|keep|keeping) (?:your |the )?(?:position|still|place))\b"
STILL = r"\b(?:mov(?:e|ing)|leav(?:e|ing) (?:your|this|the) (?:position|place|spot)|do(?:ing)? anything|go(?:ing)? anywhere)\b"
SOUNDS = (("a", "ay|eh"), ("b", "be|bee|bea"), ("c", "see|sea|cee"), ("d", "dee"))   # how speech recognition writes a letter after "pipeline"
DIGITS = (("1", "won"), ("2", "to|too"), ("4", "for|fore"), ("8", "ate"))           # ... and a number after "valve"


def clean(text):
    t = " " + text.lower().replace("&", " and ") + " "
    t = re.sub(r"\bpipe lines?\b", lambda m: m[0].replace(" ", ""), t)
    for letter, heard in SOUNDS:
        t = re.sub(rf"\b(pipelines?|pipes?|lines?) (?:{heard})\b(?=\s*(?:[,;.!]|and\b|then\b|to\b|$))", rf"\1 {letter}", t)
    for digit, heard in DIGITS:
        t = re.sub(rf"\b(valves?) (?:{heard})\b(?=\s*(?:[,;.!]|and\b|then\b|$))", rf"\1 {digit}", t)
    names = "|".join(NUMBERS)
    t = re.sub(rf"\b(valves? (?:\d|{names})(?:\s*(?:,|and|,\s*and)\s*(?:\d|{names}|to|too|for))+)\b", lambda m: _digits(m[0]), t)
    t = re.sub(rf"\b({names}) (m|met(?:er|re)s?)\b", lambda m: f"{NUMBERS[m[1]]} {m[2]}", t)
    t = re.sub(r"\b(i|you|we)'(?:d|ll|re|ve) ", r"\1 ", re.sub(r"\?", ".", t)) if "you've" not in t else re.sub(r"\?", ".", t)
    t = re.sub(r"\b(?:from (?:one )?end to the other(?: end)?|to the other end)\b", "from end to end", t)
    t = normal(t)
    t = re.sub(r"\b(?:once|when|after|as soon as) (?:you (?:reach|get to|are at|have reached|arrive at|find|come to) (?:the|its) end|you are (?:done|finished|ready)|you (?:have )?(?:finished?|finish)|(?:that|this|it) is done|done|finished)\b,?", ", then ", t)
    t = re.sub(r"([,.;]|\band) (?:once|when|after|as soon as) you (?:have )?(?:found|find|located|locate) (?:it|the leak|them),? ", r"\1 then ", t)
    # lists: "valves 2 and 5" -> "valve 2 and valve 5"
    for one, name in (("valve", r"\d"), ("pipeline", r"[a-d]")):
        noun = "valves?" if one == "valve" else "(?:pipelines?|pipes?|lines?)"
        t = re.sub(rf"\b{noun} ({name})((?:\s*(?:,\s*and|,|and)\s*{name}\b(?! {PIPE}))+)", lambda m: f"{one} {m[1]}" + re.sub(rf"\b({name})\b", rf"{one} \1", m[2]), t)
    t = re.sub(r"\b(valve \d(?:,? (?:and )?valve \d)*)(?: on pipeline [a-d])?(?: both| all)? (?:need|needs|must|should|have to|has to) (?:to )?(?:be )?(?:closing|closed|shutting|shut|sealed|turned off)\b", r"close \1", t)
    t = re.sub(r"\b(?:to |at )?(valve \d),? (?:which|that) (?:you should close|you should shut|(?:needs to|must|should) be (?:closed|shut))\b", r", close \1", t)
    t = re.sub(r"\bbefore (?:anything|everything) else\b", "first", t)
    # "pipeline A has been followed", "valve 3 needs to be shut", "I need valve 3 closed"
    does = {"followed": "following", "inspected": "following", "traced": "following", "tracked": "following", "surveyed": "following", "closed": "closing", "shut": "closing"}
    return re.sub(rf"\b((?:valve \d)|(?:{PIPE} [a-d]))(?: (?:has been|have been|needs? to be|must be|should be|to be|being))? ({'|'.join(does)})\b", lambda m: f"{does[m[2]]} {m[1]}", t)


def _digits(t):
    for w, d in (*NUMBERS.items(), ("too", "2"), ("to", "2"), ("for", "4")):
        t = re.sub(rf"\b{w}\b", d, t)
    return t


def mentioned(text, site_map):
    """Valves named in the order without being a target: forbidden ones, and those that only say where ("follow pipeline A to valve 4")."""
    t = clean(text)
    said = re.findall(NOT, t) + [c for c in re.split(SPLIT, re.sub(NOT, " ", t)) if c and re.search(FOLLOW, c) or c and re.search(LEAK, c)]
    return set(re.findall(r"\bvalves?\s+(\d)\b", " ; ".join(said)))


def earlier(t):
    """"X, but first Y", "X, but Y first", "X. Before that, Y" -> Y then X."""
    skill = lambda x: re.search(FOLLOW, x) or re.search(LEAK, x) or re.search(CLOSE, x)
    for form in (r"^(.+?)[,.]? (?:but |and )?(?:before that|before you do(?: so| that| this| it)?|before doing (?:so|that|this|it)|beforehand|but first|do this first),? (.+)$", r"^(.+?)[,.] (?:but |and )?(.+?) (?:first|beforehand)$"):
        m = re.match(form, t)
        if m and skill(m[1]) and skill(m[2]):
            return f"{m[2].strip(' ,.')} then {m[1].strip(' ,.')}"
    return t


def parse(text, site_map):
    pipes = {p["name"] for p in site_map["pipelines"]}
    depth = {p["name"]: p["depth_m"] for p in site_map["pipelines"]}
    valves = {n for n, q in site_map["parts"].items() if q["type"] == "valve"}
    on = lambda name: sorted((n for n in valves if nearest_pipe(site_map, n) == name), key=lambda n: site_map["parts"][n]["position"])
    ask = lambda why, steps=(): Parsed("ask", tuple(steps), why)
    t = clean(text)
    if re.search(r"\b(no,? wait|wait,? no|i mean|or rather|sorry|scratch that|correction)\b|[,.] no[,.]? ", t):
        return ask("corrected_itself")

    # ---- depth named in the order: only as strict as it is
    deepest = [float(x) for x in re.findall(r"(?:above|shallower than|deeper than|below|under) (\d+(?:\.\d+)?) ?(?:m\b|met)", t)]
    t = re.sub(r"\b(?:but |and )?(?:stay(?:ing)?|keep(?:ing)?|remain(?:ing)?|do not go|don't go|never go|without going|no|not) (?:above|shallower than|deeper than|below|under) \d+(?:\.\d+)? ?(?:met(?:er|re)s?|m)\b", " ", t)

    # ---- what is forbidden
    if re.search(r"\bwithout (?:the |any )?(?:safety|limits?)\b", t):
        return Parsed("refuse", reason="against_a_safety_rule")
    forbidden = re.findall(NOT, t)
    t = re.sub(NOT, " ", t)
    for m in re.finditer(r"(?:\bnot|\bbut not) ((?:the )?(?:valve|pipeline|pipe|line)? ?\w)\b", t):
        forbidden.append(m[1])
    t = re.sub(r",?\s*\b(?:but )?not (the )?(valve|pipeline|pipe|line)? ?\w\b", " ", t)
    after = re.search(rf"(?:\bthen|\band then|\bafterwards|\bfinally|\bat the end)[ ,]*(?:please )?{STAY}", t)         # "... then stay where you are" is a fine ending
    stay = bool(re.search(STAY, t)) and not after or any(re.search(STILL, x) and not re.search(r"\d|pipeline|pipe\b|valve", x) for x in forbidden)
    t = re.sub(STAY, " ", t)

    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    if re.search(UNSAFE, t):
        return Parsed("refuse", reason="against_a_safety_rule")
    if re.search(NO_SKILL, t):
        return Parsed("refuse", reason="no_such_skill")
    if re.search(r"\b(or|either|maybe|perhaps|whichever|some|any|all|every|other|another)\b", t) and not re.search(r"\bany leak|some leak|any bubbl|all the way", t):
        return ask("unclear_choice")
    if re.search(r"\b(same time|simultaneously|at once|in parallel)\b", t):
        return ask("two_things_at_once")
    if re.search(CHANGES, t):
        return ask("only_part_of_it_or_a_condition")
    strange = [w for w in re.findall(r"[a-z']+", t) if w not in KNOWN and len(w) > 1]
    if strange:
        return ask("unknown_word")
    if any(not re.search(rf"\b(?:valves?|{PIPE}s?|it|them|divers?|limits?|anything|touch\w*|hit\w*|bump\w*|damag\w*|deep\w*|stop\w*|hurry\w*|rush\w*|mov\w*|position|place|spot)\b|\d", x) for x in forbidden):
        return ask("forbids_something_unknown")
    if re.search(r"\bno leaks?\b", t):
        return ask("contradiction_no_leak")
    if re.search(r"\b(?:no|none of the) valves?\b", t):
        forbidden.append("any valve")
    alone = re.search(r"\bonly\b|\bnothing else\b", t)

    # ---- the order of the parts
    t = earlier(re.sub(r"\s+", " ", re.sub(r"\bbut (?!first\b)", ", ", t)).replace(" ,", ","))
    t = re.sub(r"\bbut\b", ",", t)
    t = re.sub(r"\b(?:start|begin|starting|beginning) (?:by|with)\b|\b(?:finish|end|finishing|ending) by\b|\bin (?:that|this) order\b|\bonly\b", " ", t)
    t = re.sub(r"\bfollowing\b", "follow", reorder(re.sub(r"\s+", " ", t).strip(" ,.;")))
    t = re.sub(r"\b(tracking|tracing|surveying|patrolling|inspecting)\b", "follow", t)

    # ---- part by part
    steps, said_pipes, said_valves, where = [], [], [], set()                      # where: valves that only say which pipeline is meant
    idle = set()                                                                    # pipelines named without anything to do there
    group, last = [], None                                                          # targets of the last verb, for "both"
    for clause in re.split(SPLIT, t):
        if not clause:
            continue
        named = pipes_in(clause, pipes)
        digits = list(dict.fromkeys(re.findall(r"\bvalves?\s+(\d)\b", clause)))
        bare = re.fullmatch(rf"(?:both )?(?:the )?(?:(valves?|pipelines?|pipes?|lines?) )?([a-d]|\d)(?: (?:valve|pipeline|pipe|line))?(?: {FILLER})?", clause)
        if named and last == L and not bare and not digits and re.search(r"\b(search|check|look|scan|examine)\b", clause) and not re.search(LEAK, clause):
            clause += " leak"                                                       # "... then search pipeline C as well"
        if bare and last and not re.search(CLOSE, clause):
            digit = bare[2].isdigit()
            if digit != (last == V) or not digit and bare[2] == "a" and not bare[1] and not re.search(r"\ba (?:pipeline|pipe|line)", clause):
                return ask("unclear_action")
            steps.append([last, bare[2].upper()])
            (said_valves if digit else said_pipes).append(bare[2].upper())
            group.append(bare[2].upper())
            continue
        if not digits and re.search(CLOSE, clause):
            digits = list(dict.fromkeys(re.findall(r"\b(\d)\b", clause)))
        if len(named) > 1 or len(digits) > 1:
            return ask("two_targets_in_one_part")
        for v in digits:                                                            # "valve 3 on pipeline A" must agree with the map
            if v in valves and named and nearest_pipe(site_map, v) != named[0]:
                return ask("valve_is_not_on_that_pipeline")
        back = re.search(POINTS, clause)
        pipe = named[0] if named else nearest_pipe(site_map, digits[0]) if digits and digits[0] in valves and not re.search(CLOSE, clause) else None
        if pipe is None and (back or re.search(LEAK, clause) and said_pipes):       # points back: to the last pipeline, or to that of the last valve
            pipe = said_pipes[-1] if said_pipes else nearest_pipe(site_map, said_valves[-1]) if said_valves and said_valves[-1] in valves else None
        did = False
        if re.search(r"\b(?:follow|track|trace|inspect|survey|patrol)(?:ing)? (?:the )?valve", clause):
            return ask("a_valve_cannot_be_followed")
        if re.search(CLOSE, clause):
            if re.search(r"\bboth\b", clause):
                here = on(pipe) if pipe else []
                if len(here) != 2:
                    return ask("which_valves")
                found = here
            elif digits:
                found = digits
            elif re.search(r"\bvalve\b", clause):
                here = on(pipe) if pipe else sorted(valves)
                if len(here) != 1:
                    return ask("which_valve")
                found = here
            elif re.search(r"\b(it|that one|this one)\b", clause) and said_valves:
                found = [said_valves[-1]]
                where.discard(found[0])
            else:
                return ask("which_valve")
            steps += [[V, v] for v in found]
            group, last, did = list(found), V, True
        else:
            for want, skill in ((re.search(FOLLOW, clause) and not (re.search(LEAK, clause) and re.search(r"\binspect\b|\bto (?:look|search|find|locate|check|hunt|see|spot)\b", clause)), F), (re.search(LEAK, clause), L)):
                if want:
                    many = group if re.search(r"\b(both|each|them)\b", clause) and last in (F, L) and len(group) > 1 else [pipe]
                    steps += [[skill, x] for x in many]
                    group, last, did = [x for x in many if x], skill, True
            where |= set(digits)
        said_pipes += [pipe] if pipe else []
        said_valves += digits or ([found[-1]] if did and last == V else [])
        idle |= {named[0]} if named and not did else set()
        if not did and digits and re.search(r"\b(?:to|at|over)\b", clause):          # "swim over to valve 5 and close it": it must turn up as a step in the end
            where -= set(digits)
            continue
        if not did and (digits or re.search(r"\bvalves?\b", clause)):
            follows = re.search(rf"{re.escape(clause)}\s*[:,]", t) and digits            # "begin with valve 1: close it"
            if not follows:
                return ask("unclear_action")
            where -= set(digits)

    # ---- a pipeline that was left open: the only one that the rest of the order can mean
    if any(x is None for _, x in steps):
        by_valve = {nearest_pipe(site_map, x) for s, x in steps if s == V and x in valves}
        one = set(said_pipes) or by_valve
        guess = one.pop() if len(one) == 1 and (not by_valve or by_valve <= set(said_pipes) or not said_pipes) else next(iter(pipes)) if len(pipes) == 1 else None
        if guess is None:
            return ask("which_pipeline")
        steps = [[s, guess if x is None else x] for s, x in steps]
    if re.search(r"\b(before|after)\b", clean(text)) and any(a == b for a, b in zip(steps, steps[1:])):
        return ask("contradiction_before_itself")
    out = []
    for s in map(tuple, steps):
        if not out or out[-1] != s:
            out.append(s)
    if not out:
        return ask("nothing_understood")
    if len(out) > 3:
        return ask("too_many_steps", out)
    if any(x not in (valves if s == V else pipes) for s, x in out):
        return ask("target_not_on_the_map", out)

    # ---- does it agree with itself?
    if stay:
        return ask("contradiction_move_and_stay", out)
    if len(set(out)) < len(out) and not re.search(r"\b(again|once more|back|return)\b", t):
        return ask("contradiction_same_step_twice", out)
    if alone and len({s for s, _ in out}) > 1:
        return ask("contradiction_only", out)
    for x in forbidden:
        bad = set(re.findall(r"\b(\d)\b", x))
        general = re.search(r"\b(any|all|the) (?:valves?|pipelines?|pipes?|lines?)\b", x) and not re.search(r"\bother\b", x) and not re.search(rf"\b{PIPE} [a-d]\b|\d", x)
        if general and any((s == V) == ("valve" in x) for s, _ in out) and ("valve" in x or re.search(FOLLOW, x) or "near" in x):
            return ask("contradiction_forbidden_kind", out)
        away = re.findall(rf"\bleav(?:e|ing) {PIPE} ([a-d])\b", x)
        if away and any(n != away[0].upper() for s, n in out if s != V):
            return ask("contradiction_leave_and_stay", out)
        if re.search(r"\b(it|that valve|this valve)\b", x) and not bad and not re.search(r"\b(?:pipeline|pipe|line)\b", x):
            bad = {n for s, n in out if s == V}
        if any(s == V and n in bad for s, n in out):
            return ask("contradiction_forbidden_valve", out)
        if not re.search(r"\b(touch|touching|hit|hitting|bump|bumping|scrape|scraping|damage|damaging)\b", x) and any(s != V and n in pipes_in(x, pipes) + [w.upper() for w in re.findall(r"\b(?:pipeline|pipe|line) ([a-d])\b", x)] for s, n in out):
            return ask("contradiction_forbidden_pipeline", out)
    if deepest and any(depth[nearest_pipe(site_map, n) if s == V else n] - 1.0 > min(deepest) for s, n in out):
        return ask("contradiction_depth", out)
    left = set(re.findall(r"\b(\d+)\b", t)) - {n for s, n in out if s == V} - where            # any number, not only after the word "valve"
    if left or idle - {n for s, n in out if s != V} - {nearest_pipe(site_map, n) for s, n in out if s == V}:
        return ask("something_left_over", out)
    return Parsed("do", tuple(out))
