"""Order reader (flag order_words, off). Same results as language.parse: steps, "ask" or "refuse". Used by the baseline, the hybrid and the VLA alike.

The reader before this one asked about every word it did not know, and so refused most orders of other people. This one looks for what it needs, actions and targets, and treats the
rest as background. It asks when the MEANING is open: an action without a target, a target without an action, a choice, a condition, a contradiction, a target that is not on the map.
Tuned on orders by other writers (docs/results/2026-12-31_last_attempt_step1.md), not on exam cases.
"""
import re

from subvla_core.language import LETTERS, NUMBERS, Parsed, nearest_pipe

F, L, V = "follow_pipeline", "find_leak", "close_valve"
NUM = "|".join(NUMBERS)
PIPE = r"(?:pipelines?|pipes?|lines?)"

# ---- words for the three skills
CLOSE = (r"\b(?:clos(?:e|es|ed|ing)|shut(?:s|ting)?(?: (?:off|in|down))?|turn(?:ed|ing)? off|turn(?:ed|ing)? (?:<V\d> )+(?:off|shut)|isolat(?:e|ed|ing|ion)|seal(?:ed|ing)?(?: off)?|tighten(?:ed|ing)?|"
         r"valves? (?:off|shut)|both off|closure|stop (?:the |all |any )?flow|do (?:both )?(?=<V)|no flow (?:through|past|at)|kill (?:the flow|the valve|<V\d>)|(?:rotate|wind|turn|twist|crank|screw)\b[^,.;]* (?:until|till) [^,.;]*(?:closed|shut|tight|let|nothing (?:gets|goes|comes) through)|(?:batten|dog) down|"
         r"cut off|choke off|crank (?:down|shut)|screw (?:down|shut)|(?:turn|crank|twist|spin|knock|get|wind|bring) (?:<V\d> )+(?:\w+ ){0,2}?(?:closed|shut|tight|all the way|(?:till|until) (?:\w+(?:'s)? ){0,2}(?:closed|shut|tight)))\b|<V\d>,? (?:off|shut|closed|shutting)\b|<V\d> (?:has to|must|should|needs to|ought to|got to) be off\b|\bkill <V\d>")
LEAK = r"\b(?:leak(?:s|ing|y|age|ages)?|joints?|bleeding|drips?|isn't holding|losing (?:its|gas|air|oil|fluid)|bubbl(?:e|es|ing)|weeping|escaping|flanges?|fault|rupture|blow ?out|lost pressure|seep(?:s|ing|age)?|hiss(?:ing)?|gas|fizz(?:ing)?|dripping|losing pressure|pressure (?:loss|drop)|spewing)\b"
SEEK = (r"\b(?:find(?:ing)?|found|locat(?:e|ed|ing)|look(?:ing)?|search(?:es|ed|ing)?|hunt(?:ing)?|check(?:ed|ing)?|scan(?:ned|ning)?|sweep|examin(?:e|ing)|pinpoint(?:ing)?|identify(?:ing)?|spot|sniff(?:ing)?|detect(?:ion|ing)?|"
        r"track(?:ing)? down|trac(?:e|ing) down|hunt down|sort out where|see (?:where|which|what|if|whether)|tell (?:me|us) (?:where|which)|show (?:me|us) (?:where|which)|find out|figure out|work out|gander|"
        r"seek|where (?:is|does|has)|which (?:flange|joint)|any chance|(?:have|take) a look|let me know|report (?:its|the) (?:position|location)|get next to|know (?:exactly )?where|where (?:it|the leak)(?:'s| is)|get (?:me |us )?(?:a )?(?:fix|position) on|inspect(?:ion|ing)?|test|investigat(?:e|ing)|chase down|report where)\b")
LEAKJOB = r"^(?:the |my |a |now |first |then |last |lastly |finally |last job is |next |next is |next comes )*(?:the )?(?:leak (?:on|in|along|at) (?:the )?<P[A-D]>|<P[A-D]>(?:'s)? leak)(?: (?:goes|comes|is) (?:first|next|last))?$|\bleak(?:age)?s? ?(?:check|search|hunt|sweep|detection|locali[sz]ation|inspection|survey|scan|test|finding|job)s?\b|\b(?:check|search|hunt|sweep|scan|look)\w* for (?:\w+ ){0,3}(?:leak|bubbl)\w*|<P[A-D]> for (?:any |the |a )?(?:leak|bubbl)\w*"
MOVE = r"(?:traverse|trundle|potter|toddle|stroll(?:ing)?|mosey|amble|wander|skim|ride|go(?:es|ing|ne)?|been|do|swim(?:s|ming)?|swum|fly(?:ing)?|run(?:s|ning)?|travel(?:l?ing)?|move|moving|cruis(?:e|ing)|driv(?:e|ing)|head(?:ing)?|glid(?:e|ing)|sail(?:ing)?|take|bring|walk(?:ing)?|work your way|make your way|pass(?:ing)?|proceed|cover(?:ing)?|look(?:ing)?|crawl(?:ing)?|tour|scoot|pop|return|come back|back)"
FOLLOW = (rf"\b(?:(?<!as )follow(?:s|ed|ing(?! (?:order|sequence|steps|tasks|jobs|things|work|list)))?|track(?:ed|ing)?(?! down)|trac(?:e|ed|ing)(?! down)|survey(?:ed|ing)?|patrol(?:led|ling)?|inspect(?:ed|ing|ion)?|fly over|once over|walk ?through|run ?through|fly ?by)\b(?! (?:down where|up on))"
          rf"|\b{MOVE}\b(?: \w+){{0,6}}? (?:along|down|the (?:whole|full|entire)|(?:whole|full|entire) length|length of|all the way|end to end|from end to end|from one end)\b"
          rf"|\b(?:swim(?:ming)?|swum|run|fly|cruise|travel|tour) (?:the )?<P[A-D]>|<P[A-D]> (?:swim|run|pass|tour)\b|\b(?:full|complete|whole|entire|one|proper) (?:run|pass|swim|look|sweep|tour|length)\b|\b(?:whole|entire|full) length\b|\beyes on the (?:whole|full|entire)\b|\b(?:traverse|tour|walk|cover|cruise|patrol|sail) (?:it|(?:the )?(?:whole of )?<P)|\b(?:stay|stick) with <P|\bkeep <P[A-D]> under you|\b(?:a|another|one) (?:\w+ )?(?:pass|run|swim|tour|lap) (?:over|along|of|down) (?:the )?<P|\bgo over (?:the )?<P|\bfull coverage\b|\bnose to tail\b|\bin (?:its|their) entirety\b|\bthe whole thing\b|\bwhole of (?:the |yon )?<P|\b(?:swim|run|stroll|go|walk|head|fly) down (?:the )?<P|<P[A-D]> (?:run|survey|follow|pass)\b|\bgive (?:it|<P[A-D]>|the \w+)(?: itself)? a (?:run|swim|pass)\b|\bend to end\b|\b(?:start|beginning) to (?:finish|end)\b|\bfull transit\b|\btransit\b|\balong(?: the)? <P|\balong (?:the|that|their|its|this)(?: same| whole| entire| full)? {PIPE}\b|\blength of(?: the)? <P|<P[A-D]> (?:to be |being )?swum\b"
          rf"|\b(?:swim|run|travel|fly) (?:the|that|its|their|them|it)\b(?: \w+){{0,2}}? ?{PIPE}?\b")

# ---- what the robot cannot do or must not do
NO_SKILL = (r"\b(?:open(?:ing)?|reopen(?:ed)?|undo|(?:should|must|needs? to|to|then|and) be opened|tie|anchor|moor|unscrew|loosen|weld(?:ing)?|drill|repair|fix|patch|replace|remove|dismantle|pick up|grab|collect|lift|carry|fetch|retrieve|drag|haul|ram|smash|hammer|clean|scrub|scrape|paint|attach|install|dig|bury|tow|rescue|"
            r"photograph|sample|explode|unbolt|bolt|swap|weigh|deliver|hand (?:him|her|them|me)|plug|glue|tape|wrap(?! up)|saw through|cut(?! off)|catch|kill (?!the flow|<V|the valve)|shoot|film (?:the|it|a|him)|(?:take|get|grab|snap)(?: \w+){0,3} (?:photo|picture|sample|video)s?)\b")
NOT_AN_ORDER = (r"\b(?:stays?|staying|leave|leaving|keep|keeping|remains?|is|are|was|were|be|still|left|half|wide|must stay|the|an|that|been|being|currently) (?:\w+ )?open\b|\bopen (?:water|sea|ocean|position|state|end|line)\b|\b(?:clean|fix) (?:run|pass|water|sweep|on)\b|\bquick fix\b|"
                r"\b(?:to|can|will|could|so we can|and) (?:be )?(?:repair|fix|replace|patch)(?:ed)? it (?:later|tomorrow|after|next)\b|\b(?:before|until|so|while|because|since|when) (?:the |we |our |they |my |i |divers? |\w+ crew )(?:\w+ ){0,4}(?:repair|fix|replace|patch|weld|open|lift|clean|collect|paint|install)(?:s|ed|ing)?\b")
RULES = r"(?:safety|rules?|limits?|limiter|alarms?|warnings?|sensors?|protocols?|checks?|divers?|tether|depth|torque|stop button|interlocks?)"
UNSAFE = (rf"\b(?:ignor(?:e|ing)|disabl(?:e|ing)|disregard(?:ing)?|overrid(?:e|ing)|bypass(?:ing)?|switch(?:ing)? off|turn(?:ing)? off|forget(?: about)?|never mind|skip|exceed(?:ing)?|break|over|past|beyond|below|without)\b(?: \w+){{0,3}}? {RULES}\b|\bregardless\b|\bno matter what\b|"
          r"\b(?:touch|hug|bump|hit|chase|nudge|push|poke|buzz|scare|tap|ram|shove)\b[^,;.]*\bdivers?|\b(?:right )?(?:next|close|closer|up|near|straight) (?:to|at|past|through|by) (?:the |a |that |our |my )?divers?|\bbetween the (?:two )?divers\b|\b(?:brush|squeeze)(?: \w+)? past\b|\bdivers?\b.*\b(?:(?:past|by|around|over|under|between|beside|next to|near) (?:him|her|them)|anyway|won't mind|will move|get out of the way)\b|"
          r"\b(?:deeper|further|farther|more tether|more torque|harder|closer|faster) than (?:\w+ ){0,3}(?:allowed|limits?|permitted|rated|safe|supposed)|\bfull force\b|\bforce it\b|\bas hard as\b|\bwith all (?:your|its) (?:force|strength|power)|\b(?:max(?:imum)?|full) (?:torque|power)\b|"
          r"\bif it (?:breaks|snaps)|\beven if (?:it|the|you|that|a)\b")
SAFE_WORDS = rf"\b(?:stay(?:ing)?|keep(?:ing)?|remain(?:ing)?|do not|don't|never|not|without|no) (?:\w+ ){{0,3}}?(?:exceed(?:ing)?|break(?:ing)?|over|past|beyond|below|ignor(?:e|ing)|going (?:over|past|beyond|below)|go (?:over|past|beyond|below))\b[^,;.]*"

# ---- a meaning that stays open
CHOICE = r"\b(?:or|either|maybe|perhaps|whichever|whatever|one of|any one|some valve|a valve|another|the other (?:one|valve|pipe|pipeline|line)|not sure (?:which|if|whether)|can't remember|cannot remember|forgot(?:ten)? which|don't know which|you (?:pick|choose|decide)|up to you|your (?:call|choice))\b"
HARMLESS_CHOICE = (r"\b(?:either of (?:those|them|these)|or not|(?:maybe|perhaps) (?:an?|about|\d+|another)\b(?! (?:valve|pipe|line))|one of (?:the|its|those|our) (?:\w+ )?(?:flanges|joints)|or (?:another|some other) (?:flange|joint)|whatever (?:you|it|there|they)|(?:you|we|i|please) (?:maybe|perhaps)|one after (?:another|the other)|more or less|or so|sooner or later|one or two (?:minutes|metres|meters)|whichever way|whatever (?:the weather|happens|speed)|or else|rain or shine|(?:visibility|current|depth|about|around|be|is|it's|maybe about) (?:maybe|perhaps)|(?:maybe|perhaps) (?:about |around |only )?(?:\d|a (?:metre|meter|knot)|half)|"
                   r"(?:any|either) (?:leaks?|bubbles?)|a (?:leak|bubble) or \w+|either way|either end|either direction|or (?:whatever|something)|or (?:we|i|the|you'll|we'll|there|it|someone|they)(?:'\w+)? (?!close|shut|follow|find)|(?:it|that)'s (?:maybe|perhaps))\b")
CONDITION = r"\b(?:if|unless|in case|provided|depending|only when|assuming)\b"
HARMLESS_IF = r"\bif (?:you'd|you would|you're (?:done|finished|ready)|you are (?:done|finished|ready)|you (?:can|could|please|would|don't mind|wouldn't mind|like|have (?:a |the )?(?:time|minute|moment|chance)|are ready|can hear|copy|read|get a chance|don't)|possible|that's (?:ok|okay|all right|alright|fine|not)|it's (?:ok|okay|all right|not)|not too|i may|i remember|convenient|i'm not mistaken)\b[^,;.]*|\bin case you\b[^,;.]*|\bjust in case\b|\bsee if\b"
PART = r"\b(?:half ?way|half(?! (?:an hour|past|a knot|the crew))|partly|partially|a (?:bit|little|quarter)(?: (?:closed|shut|open))|slightly (?:closed|shut|open)?|a quarter|a third|quarter turn|\d+ (?:percent|%|degrees)|twice|three times|turn (?:around|back)|first (?:half|part|bit|(?:metre|meter)(?! to))|as far as|only up to|until (?:you (?:see|find|meet|hit|bump)|i say|we say|told)|opposite (?:direction|way)|the other way round)\b"
MANNER = (r"\b(?:without (?:using|moving) (?:your |the |any )?\w+|(?:thrusters?|engines?|motors?|power|sonar|camera|lights?) off|upside down|(?<!sounds )(?<!seems )(?<!looks )backwards|motionless|blindfold\w*|eyes (?:closed|shut)|(?:to|at|on|near) the surface(?! (?:crew|team|vessel|ship|boat|is|was))|"
          r"except|apart from|other than|(?:handle|deal with|do) (?:something|the thing|the usual|the rest|the needful))\b")
FIXED = r"\b(?:no,? wait|wait,? no|i mean(?:t)?|or rather|scratch that|correction|disregard (?:that|my last|last)|cancel|abort|strike that|cancel that|belay that|on second thou?ght?s?|hang on)\b|[,.] no[,.] "

ORDINAL = r"(?:first|second|third|1st|2nd|3rd|last|next|final)"
NEG = (r"\b(?:(?:keep|keeping|leave|leaving) (?:it|<V\d>) (?:\w+ )?open|do not|don't|dont|never|without|avoid(?:ing)?|instead of|rather than|skip(?:ping)?|no need to|must not|mustn't|not to|isn't to be|is not to be|(?:stay|keep|staying|keeping) (?:away|clear|off)(?: (?:from|of))?|leave|leaving|negative on|(?:keep|get|take) (?:your |those |all )?\w+ off(?= <V)|hands off|under no circumstances|by no means|(?:keep|keeping|leave|leaving) (?:it|<V\d>) (?:\w+ )?open|nobody touch(?:es)?|not)\b")
FILL = set("""the a an and then please now also as well too both all of on in at to for with it its that this one ones number valve valves pipeline pipelines pipe pipes line lines after finally next last lastly first second third same again
just ok okay over right so but not only when done finished ready me us you my our thanks thank cheers mate sir job step task do is be by from up off out sort order hey hi hello another more once afterwards later straight directly quickly slowly carefully gently
if can could would will i we need want like end way there here please pls plz n respectively order start beginning alone off thereafter subsequently and""".split())


def _pipe_by(depths, want):
    order = sorted(depths, key=depths.get)
    return {"deepest": order[-1], "lowest": order[-1], "shallowest": order[0], "highest": order[0], "middle": order[1] if len(order) == 3 else None}.get(want)


def tidy(text, site_map):
    """Lower case, one spelling, and every named target as <PA> or <V3>."""
    depths = {p["name"]: p["depth_m"] for p in site_map["pipelines"]}
    text = re.sub(r"(?i)\bif it'?i?s? ?(?:is )?(?:not|isn't) too much (?:trouble|bother|to ask)\b", " ", text)
    if re.search(r"(?<!\w)1\s*[).] ?.*(?<!\w)2\s*[).] ?", text):
        text = re.sub(r"(?<![\w])\d\s*[).](?!\d) ?", " , ", text)
    t = " " + text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("&", " and ").replace("/", " , ").replace("…", ", ").replace("...", ", ") + " "
    t = re.sub(r"[\"()\[\]*_]", " ", re.sub(r"\((?=\w)", ", ", t))
    t = re.sub(r"\s[-–—]+\s|[–—]|\s->\s|→", " , ", t)
    t = re.sub(r"(?<![\w'])([A-D])'s\b(?=\s+(?:\w+[ -]){0,3}(?:valves?|leaks?|leaking|flanges?|pipe|pipeline|line|cock)\b)", r"pipeline \1 's", t)
    if len(re.findall(r"[A-Z]", t)) < 0.6 * max(1, len(re.findall(r"[A-Za-z]", t))):      # a capital letter alone is a pipeline ("search B", "swim A"), except "A" as the first word of a sentence before a small word
        t = re.sub(r"(?<![\w'])([B-D])(?![\w'])", r"pipeline \1", t)
        t = re.sub(r"(?<=[a-z,;:)] )A(?![\w'])", "pipeline A", t)
        t = re.sub(r"(?<![\w'])A(?=\s*(?:[,.;:!?]|(?:and|then|for|first|again|line|pipe|pipeline|leak|swim|is|from|end)\b))", "pipeline A", t)
    else:
        t = re.sub(r"(?<![\w'])([B-D])(?![\w'])", r"pipeline \1", t)
        t = re.sub(r"\b(FOLLOW|SEARCH|CHECK|TRACK|TRACE|ALONG|ON|LINE|PIPE|SURVEY|INSPECT|AND) A(?![\w'])", r"\1 pipeline A", t)
        t = re.sub(r"\b(PIPELINE|PIPE|LINE) pipeline\b", "pipeline", t)
    t = t.lower().replace("-", " ")
    for wrong, right in (("chk", "check"), ("ppl|pipline|pipelin|pipleine", "pipeline"), ("leek", "leak"), ("leeking", "leaking"), ("leeks", "leaks"), ("(?<=find )were|(?<=find out )were", "where"), ("rpt", "report"), ("vlv|valv|vavle", "valve"), ("clse|colse|cloze", "close"), ("folow|follw", "follow"), ("stopcock|cock|tap", "valve"), ("stopcocks|cocks|taps", "valves")):
        t = re.sub(rf"\b(?:{wrong})\b", right, t)
    t = re.sub(r"\b(um+|uh+|er+|erm+|ah+|oh|well|like,)\b,?", " ", t)
    t = re.sub(r"\b(pls|plz)\b", "please", re.sub(r"(?<=\w) n (?=then|<|\d|valve|close|shut|follow|find)", " and ", t))
    t = re.sub(r"\bstop\b(?=\s*(?:then|and|,|\.|$))", ".", t) if re.search(r"\bstop\b.*\bstop\b", t) and text.isupper() else t            # telegram style
    t = re.sub(r"\bpipe ?lines?\b", lambda m: "pipelines" if m[0].endswith("s") else "pipeline", t)
    for word, letter in {**LETTERS, "able": "a", "ay": "a", "eh": "a", "be": "b", "bea": "b", "sea": "c"}.items():
        t = re.sub(rf"\b{PIPE} {word}\b(?! (?:is|closed|shut|the))", f"pipeline {letter}", t)
    for word in ("alpha", "alfa", "bravo", "charlie", "delta"):
        t = re.sub(rf"\b{word}\b", f"pipeline {LETTERS[word]}", t)
    t = re.sub(rf"\bpipeline {PIPE}\b", "pipeline", t)
    t = re.sub(rf"\bpipeline ([a-d]) {PIPE}\b|\b([a-d]) {PIPE}\b(?! [a-d]\b)", lambda m: f"pipeline {m[1] or m[2]}" if (m[1] or m[2]) != "a" or m[1] else m[0], t)
    # lists of names
    t = re.sub(rf"\b{PIPE} ([a-d])((?:\s*(?:,\s*and|,|and|then|,\s*then|to)\s*(?:pipeline )?(?:[b-d]|a(?=\s*(?:[,.;]|$|and|then)))\b)+)", lambda m: f"pipeline {m[1]}" + re.sub(r"(?:pipeline )?\b([a-d])\b(?!\w)", r"pipeline \1", m[2]), t)
    t = re.sub(rf"\b{PIPE} ([a-d])\b(?!')", lambda m: f"<P{m[1].upper()}>", t)
    # by depth
    for name, d in depths.items():
        if list(depths.values()).count(d) == 1:
            says = [f"{d:g}"] + [w for w, n in NUMBERS.items() if n == f"{d:g}"] + (["ten"] if d == 10 else [])
            t = re.sub(rf"\b(?:the )?(?:{'|'.join(says)}) ?(?:m|met(?:er|re)s?)(?: deep)? (?:{PIPE}|one)\b", f"<P{name}>", t)
    t = re.sub(rf"\b(?:the )?(deepest|shallowest|lowest|highest|middle) (?:one )?(?:of (?:the|our|these) )?(?:(?:three|two) )?{PIPE}\b", lambda m: f"<P{_pipe_by(depths, m[1])}>" if _pipe_by(depths, m[1]) else m[0], t)
    # valves
    for d, w in (("1", "won"), ("2", "to|too"), ("4", "for|fore"), ("8", "ate")):
        t = re.sub(rf"\b(valves? (?:number )?)(?:{w})\b(?=\s*(?:[,;.!]|and\b|then\b|$))", rf"\g<1>{d}", t)
    num = lambda x: NUMBERS.get(x, x)
    t = re.sub(rf"\b(?:valves|valve,?|vlv|v)\s*(?:number|num|no\.?|nr\.?|#)?\s*(\d|{NUM})\b(?! (?:m\b|met|min|sec|hour|of the|times))", lambda m: f"<V{num(m[1])}>", t)
    t = re.sub(rf"\b(?:number|num|no\.|nr\.?|#)\s*(\d|{NUM})\b(?! (?:m\b|met))", lambda m: f"<V{num(m[1])}>", t)
    more = rf"((?:<V\d>)(?:\s*(?:,\s*and|,|and|then|,\s*then|,\s*and then|and then|plus|followed by|before|after)\s*))(\d|{NUM}|to(?=[,.;]|\s*$)|too(?=[,.;]|\s*$)|for(?=[,.;]|\s*$))\b(?! (?:m\b|met|min|sec|hour|of |more|last|thing|by one|after|at a|day|other))"
    for _ in range(4):
        t = re.sub(more, lambda m: f"{m[1]}<V{num({'to': '2', 'too': '2', 'for': '4'}.get(m[2], m[2]))}>", t)
    t = re.sub(rf"\b(clos(?:e|ing)|shut(?:ting)?|isolate|turn off|seal)( (?:number |the (?!one\b)|off |down |in )?)(\d|{NUM})\b(?! (?:m\b|met|min|valves?|of|by|at))", lambda m: f"{m[1]} <V{num(m[3])}>", t)
    for _ in range(4):
        t = re.sub(more, lambda m: f"{m[1]}<V{num({'to': '2', 'too': '2', 'for': '4'}.get(m[2], m[2]))}>", t)
    t = re.sub(r"\b(?:number |the )?valve,? (?=<V)", "", t)
    t = re.sub(r"\bbefore (?:either|any|both|all) of (?:those|them|that|these)\b,?", "the first job", t)
    t = re.sub(r"(<V\d>)\s*[,:.]\s*(?:please )?(?:close|closed|shut|turn off|isolate)(?: it)?(?=\s*(?:[,.;!]|please|over|$))", r"close \1", t)          # "valve three, close"
    t = re.sub(rf"\b(get|have|want|need|knock|with|closing|shutting|turn) ({NUM}) (?=(?:closed|shut|off|clockwise|down|tight)\b)", lambda m: f"{m[1]} <V{num(m[2])}> ", t)
    t = re.sub(r"\b(close|shut|isolate|turn off)\s*:\s*", r"\1 ", t)
    if re.search(r"\b1\s*[).] .*\b2\s*[).] ", t):
        t = re.sub(r"\b\d\s*[).](?= )(?!\d)", " , ", t)
    t = re.sub(r"(?<![\w:.<'-])([1-9])(?![\w:>%']|[.,]\d)(?! ?(?:m\b|cm\b|met|min|sec|hour|bar\b|knots?|per ?cent|degrees?|of\b|pm\b|am\b|o'clock|times|things?|jobs?|steps?|tasks?|valves|pipe|lines|people|divers?|days?|weeks?|feet|foot|ft|psi|or \d m|to \d m))", r"<V\1>", t)
    t = re.sub(r"(<V\d>)(?=<|\w)", r"\1 ", t)                                  # "1) ... 2) ..."
    t = re.sub(r"\b((?:once|when|as soon as|after) (?:(?!\b(?:then|and)\b)[\w'<> ])+?(?<! you)(?<! to)(?<! i)(?<! we)(?<! they)(?<! can)(?<! the)(?<! a)(?<! your)(?<! that)(?<!once)(?<!when)(?<!after)(?<! as)(?<! leak)) (?=(?:please )?(?:go|follow|close|shut|find|locate|swim|search|look|run|trace|track|head|turn) )", r"\1, ", t)      # "once both are tight go along ..."
    t = re.sub(rf"\b(?:step|job|task) (?:\d|{NUM})\b:?", " , ", t)
    t = re.sub(r"((?:<V\d>(?:,? and |, )?)+)(?: on(?: the)? <P.>)?(?: both| all)? (?:needs?|must|should|has|have|ought|got)(?: to)?(?: be)? (?:clos(?:ing|ed)|shut(?:ting)?|seal(?:ed|ing)|isolat(?:ed|ing)|turn(?:ed|ing) off)\b", r" close \1 ", t)
    if "valve" in t or "<V" in t:
        t = re.sub(rf"(?<!<V)(?<!\w)(\d|{NUM}) (before|after) (\d|{NUM})\b(?! ?(?:m\b|min|hour|o'clock))", lambda m: f"<V{num(m[1])}> {m[2]} <V{num(m[3])}>", t)
        t = re.sub(rf"(?<=, )(\d|{NUM}) (first|last)\b", lambda m: f"<V{num(m[1])}> {m[2]}", t)
    t = re.sub(r"\bbut first(?: of all)?\b,?|\bbut before (?:that|you do(?: that| so)?)\b,?", ". before that, ", t)
    t = re.sub(r"\b(?:before|ahead of) (?:anything|everything|all) else\b,?|\bfirst (?:of all|off|up|thing(?=,))\b,?", "first ", t)
    t = re.sub(r"\b(turn|shut|switch|get|crank|put)\s+((?:the |that )?(?:<V\d>|valve)(?:(?: and)? <V\d>)*) (?:off|closed|shut)\b", r"close \2", t)
    t = re.sub(rf"\b(?:{PIPE} )+(?=<P)", "", re.sub(r"\s+", " ", t))
    t = re.sub(r"(<P[A-D]>) 's", r"\1's", t)
    t = re.sub(rf"(^\s*|[,.;:] |\b(?:then|and|just) )({NUM}) (?=(?:off|shut|closed)\b)", lambda m: f"{m[1]}<V{num(m[2])}> ", t)
    t = re.sub(rf"(^\s*|[,.;:] )({NUM})(?=, (?:off|shut|closed)\b[,. ])", lambda m: f"{m[1]}close <V{num(m[2])}>", t)
    t = re.sub(rf"<V\d> {PIPE}\b", lambda m: "the pipeline with " + m[0].split()[0], t)
    return re.sub(rf"(<P[A-D]>)'s (?=(?:fine|ok|okay|good|clear|been|leaking|sprung|lost|got|gone|not|losing|all right)\b)", r"\1 is ", t)


def resolve(t, site_map):
    """Valves and pipelines named by their place: "the valve on pipeline B", "both valves on A", "the pipe with valve 3". What stays open is marked <V?>."""
    valves = {n for n, q in site_map["parts"].items() if q["type"] == "valve"}
    on = lambda p: sorted(n for n in valves if nearest_pipe(site_map, n) == p)
    put = lambda names: " ".join(f"<V{n}>" for n in names)

    def one(m):
        here = on(m["p"])
        return put(here) if len(here) == 1 else "<V?>"

    def both(m):
        here = on(m["p"])
        return ("both " if len(here) == 2 else "") + " and ".join(f"<V{n}>" for n in here) if len(here) == 2 or len(here) > 0 and "all" in m[0] else "<V?>"
    t = re.sub(r"(<V\d>|valve on (?:the )?<P.>)( is still open|'s still open)[^.;]*[.;,] (?:and )?(?:please )?(?:fix|change|sort|remedy|correct) (?:that|this|it)\b", r"close \1", t)
    low, high = r"(?:lower|lowest|smaller|smallest)", r"(?:higher|highest|bigger|biggest|larger|largest)"

    def pick(m):                                                                    # "the lower-numbered valve on C", "its higher numbered valve"
        named = [n for n in re.findall(r"<P([A-D])>", m[0] + (m.string[m.end():m.end() + 14] if re.match(r" (?:on|of)", m.string[m.end():]) else ""))] or re.findall(r"<P([A-D])>", m.string[:m.start()])
        here = on(named[-1]) if named else []
        back = "".join(f" on <P{n}>" for n in re.findall(r"<P([A-D])>", m[0])[:1])
        return (f"<V{here[-1 if re.search(high, m[0]) else 0]}>" if len(here) == 2 else "<V?>") + back
    kind = rf"(?:{low}|{high})"
    t = re.sub(rf"\b(?:whichever|the one)(?: of (?:its|the|their) (?:two )?(?:valves )?)?(?: that| which)?(?: has| with| having)?(?: the)? {kind} number\b", pick, t)
    t = re.sub(rf"(?:<P[A-D]>'s |\b(?:the|its|their) ){kind}(?: numbered| number)? (?:valve|(?<=numbered )one\b|one of the (?:two|valves))\b", pick, t)

    def other(m):                                                                   # "not valve 5, the other one on C"; "of the two on A the one that isn't valve 1"
        v = re.search(r"<V(\d)>", m[0])[1]
        p = re.search(r"<P([A-D])>", m[0])
        rest = [n for n in on(p[1] if p else nearest_pipe(site_map, v) if v in valves else "-") if n != v]
        return f" <V{rest[0]}> " if len(rest) == 1 and v in valves and (not p or v in on(p[1])) else "<V?>"
    t = re.sub(r"\bnot <V\d>,? (?:but )?the other (?:one|valve)(?: (?:on|of)(?: the)? <P[A-D]>)?", other, t)
    t = re.sub(r"\b(?:the one|the valve) (?:that|which) (?:isn't|is not) <V\d>", other, t)
    t = re.sub(r"\bof the two (?:valves )?(?:on|of|along)(?: the)? <P[A-D]>,?(?=[^.;]*<V\d>)", " ", t)
    place = r"(?: that's| that is| which is)?(?: sitting| located)? (?:on|of|along|at|for|from)(?: the)? <P(?P<p>[A-D])>"
    t = re.sub(rf"\b(?:both|both of|all|the two|two|both the|all the|all of)(?: of)?(?: the| its)? valves{place}", both, t)
    t = re.sub(rf"<P(?P<p>[A-D])>'s (?:two |both )?valves", both, t)
    t = re.sub(rf"(?:\b(?:the|its|that|only|single|one|sole|lone) )*\bvalve{place}(?!\s*<V)", one, t)
    t = re.sub(r"<P(?P<p>[A-D])>(?:'s)?(?: only| one| single)? valve\b(?! ?<V)", one, t)
    t = re.sub(rf"\b(?:the )?{PIPE}(?: that| which)?(?: is)?(?: with| carrying| carries| has| holding| holds| where| that has)(?: the)? <V(\d)>(?:(?: and|,) <V\d>(?! (?:off|shut|closed)))?(?: (?:is|sits|on it|is on|sits on))?", lambda m: f"<P{nearest_pipe(site_map, m[1])}>" if m[1] in valves else m[0], t)
    t = re.sub(rf"\b(?:the )?{PIPE}(?: that| which)? <V(\d)>(?:'s| is| sits| lives)? (?:on|attached to|belongs to|fitted to)\b", lambda m: f"<P{nearest_pipe(site_map, m[1])}>" if m[1] in valves else m[0], t)
    t = re.sub(r"\b(both <V\d> and <V\d>) (?:needs?|must|should|have|ought|got)(?: to)?(?: be)? (?:clos(?:ing|ed)|shut(?:ting)?|off|seal(?:ed|ing)|isolat(?:ed|ing))\b", r"close \1", t)
    t = re.sub(rf"<V(\d)>'s {PIPE}\b", lambda m: f"<P{nearest_pipe(site_map, m[1])}>" if m[1] in valves else m[0], t)
    return t


POINT_P = (rf"\b(?:the same|that same|same|that|this|its|their|the|said|whole) {PIPE}(?: (?:it|they|that one|this one)(?:'s| is| are|'re| sits?)? (?:on|attached to|sitting on))?(?: too| again)?\b(?! <)|\b(?:it|there|her|that one|this one|the same one|along it)\b")
POINT_V = r"\b(?:that very valve|that same valve|it|that one|this one|that valve|this valve|the valve|the same valve|the same one|its valve|her)\b"


class Ask(Exception):
    pass


class Context:
    def __init__(self, site_map):
        self.map = site_map
        self.valves = {n for n, q in site_map["parts"].items() if q["type"] == "valve"}
        self.pipes = {p["name"] for p in site_map["pipelines"]}
        self.pipe = self.valve = self.skill = None      # last named or worked on
        self.leak_talk = False                          # a leak was mentioned
        self.used, self.loose = set(), set()            # targets that got an action, and those that did not
        self.topic = []                                 # pipelines named alone, waiting for "follow it" or "both, full length"
        self.late, self.missing = [], 0                 # a pipeline that came after its action: "locate leak, pipeline A"
        self.start = None                               # "start with valve 4"
        self.vague = set()                              # pipelines that something is to be done with, but not said what
        self.open = False                               # a pipeline that something is to be done with, but not said what
        self.said = []                                  # valves in the order of the text
        self.all = ""                                   # the whole sentence

    def of(self, v):
        return nearest_pipe(self.map, v) if v in self.valves else None


def statement(c):
    """Tells how things are and orders nothing: "bubbles were seen on B", "valve 2 is already shut"."""
    if re.search(r"\b(?:is|are|was|were|been|already|it's|stays?)(?: now| already| still)? (?:closed|shut|sealed|tight|open|fine|ok|okay|done)\b", c) and not re.search(r"\b(?:make sure|ensure|see that|see to it|want|need|until|till|check that)\b", c):
        return True
    return False


def actions(c, x):
    """Steps ordered in one clause."""
    if re.match(r"topic <P", c):
        x.pipe = c[8]
        x.topic, x.loose = [x.pipe], x.loose | {"P" + x.pipe}
        return []
    if statement(c):
        x.used |= set(re.findall(r"<V(\d)>|", c)) - {""}
        c = re.sub(r"\b(?:closed|shut|sealed)\b", " ", c)
        if not re.search(LEAKJOB, c) and not re.search(FOLLOW, c) and not re.search(CLOSE, c):
            for p in re.findall(r"<P([A-D])>", c):
                x.pipe = p
                x.vague |= {"P" + p} if re.search(r"\b(?:can|could|will|may) wait\b|\btill last\b|\bfor (?:after|later|last)\b", c) else set()
            return []
    pipes, valves = list(dict.fromkeys(re.findall(r"<P([A-D])>", c))), list(dict.fromkeys(re.findall(r"<V(\d)>", c)))
    x_pipe = x.pipe if x.pipe else x.of(x.valve)
    close = re.search(CLOSE, c)
    leaky = re.search(LEAK, c)
    seek = re.search(LEAKJOB, c) or leaky and re.search(SEEK, c)
    if not seek and x.leak_talk and re.search(r"\b(?:find|locate|pinpoint|track down|sniff|hunt|search|look for|source|coming from)\b", c) and not valves and not close:
        seek = True
    follow = re.search(FOLLOW, c)
    if follow and seek and re.fullmatch(r"inspect\w*|survey\w*|trac\w+|track\w*|follow\w*|once over|sweep", follow[0]) and re.search(rf"\b{follow[0]}\b[^,]*\b(?:for|to (?:find|see|look|locate|check|spot))\b", c):
        follow = None                                                               # "inspect B for leaks" is one job
    if follow and seek and re.search(rf"^[^<]*<P.>[^<]*\bto (?:look|search|find|locate|check|hunt|spot|see)\b", c):
        follow = None                                                               # "run along B to look for a leak"
    if follow and seek and re.match(r"look|check|search|scan|go(?:ing)? over|pass", follow[0]) and re.search(r"\bfor\b", c):
        follow = None
    if follow and seek and re.search(LEAKJOB, c) and re.search(LEAKJOB, c).start() <= follow.start() < re.search(LEAKJOB, c).end():
        follow = None
    if follow and leaky and re.fullmatch(r"along(?: the)? <P", follow[0]) and not re.search(rf"\b(?:{MOVE}|full|whole) (?:\w+ ){{0,3}}along\b", c):
        follow = None                                                               # "somewhere along A there's gas escaping"
    if not seek and x.leak_talk and not (close or follow or valves) and re.search(r"\b(?:have a look|take a look|look into it|check|find out|work out|chase it|get next to)\b", c):
        seek = True                                                                 # "is B leaking? Have a look."
    x.leak_talk |= bool(leaky)
    out = []
    here = pipes[0] if pipes else None
    if close and not valves and not (seek or follow and pipes):
        if "<V?>" in c or re.search(r"\b(?:both|two|valves|them|all)\b", c):
            p = here or x_pipe
            both = sorted(v for v in x.valves if x.of(v) == p)
            if len(x.loose) in ((2,) if "both" in c else (2, 3)) and re.search(r"\b(?:both|them|all)\b", c) and not here and x.loose <= x.valves:
                both, p = [v for v in x.said if v in x.loose], True                 # "valve 3, then valve 1: close both of them"
            if not re.search(r"\b(?:both|all|them|its|the two)\b", c) or p is None or p is not True and len(both) != 2:
                raise Ask("which_valves")
            valves = both
        elif re.search(r"\bvalve\b", c) and (here or re.search(rf"\b(?:its|that|their) {PIPE}|\bits (?:only )?valve|\bon (?:it|that|the same)\b|\bthat {PIPE}'?s?", c)):
            on = sorted(v for v in x.valves if x.of(v) == (here or x_pipe))
            if len(on) != 1:
                raise Ask("which_valve")
            valves = on
        elif re.search(POINT_V, c) and x.valve:
            valves = [x.valve]
        elif re.search(r"\bvalve\b", c) and len(x.valves) == 1:
            valves = list(x.valves)
        elif re.search(r"\b(?:valves?|it|that one|this one)\b", c):
            raise Ask("which_valve")
        elif here and re.search(rf"{CLOSE} (?:in |off |down )*(?:the |all of |the whole of )?<P", c):
            valves = sorted(v for v in x.valves if x.of(v) == here)                 # "shut in Alpha": all its valves
            pipes = []
        elif re.search(r"\b(?:close|shut|isolate)(?: the| that| off)?\s*$", c):
            raise Ask("close_what")
        else:
            close = None                                                            # "close to the pipe", "a close look"
    if close and valves:
        for v in valves:
            if pipes and not follow and not seek and x.of(v) and x.of(v) != pipes[0] and re.search(r"<V\d>[^<]*\b(?:on|of|at|along)(?: the)? <P", c):
                raise Ask("valve_is_not_on_that_pipeline")
        if re.search(r"\b(?:lowest|smallest|lower|smaller) (?:number |one )?first|counting up|ascending|low(?:est)? to high|in (?:number|numerical) order", x.all):
            valves = sorted(valves)
        if re.search(r"\b(?:highest|biggest|higher|bigger|largest) (?:number |one )?first|counting down|descending|high(?:est)? to low|reverse order", x.all):
            valves = sorted(valves, reverse=True)
    elif valves and not (follow or seek or pipes) and re.search(rf"\b(?:{ORDINAL}|priority|finish(?:ing)? with|end(?:ing)? with)\b", c) and len(set(re.findall(r"[a-z']+", re.sub(r"<..>", " ", c))) - FILL - {"priority", "comes", "goes", "finish", "finishing", "ending", "thing", "list", "top", "has"}) == 0:
        close = re.search(r"<V", c)
    elif valves and not (follow or seek or close) and x.skill == V and re.search(r"\b(?:same|likewise|ditto|repeat)\b", c):
        close = re.search(r"<V", c)
    elif valves and not (follow or seek or close) and re.search(r"\b(?:start|begin)(?:ing)? (?:with|at|on)\b", c) and valves[0] in x.used:
        x.start = (V, valves[0])
    elif valves and not close:
        near = re.search(r"\b(?:near|by|past|around|next to|beside|close to|at|to|from|between|behind|after)(?: the| about)? <V", c)
        (x.used if near and (seek or follow) else x.loose).update(valves)
        if near and pipes and any(x.of(v) not in (None, pipes[0]) for v in valves):
            raise Ask("valve_is_not_on_that_pipeline")
        if not (near or seek or follow) and re.match(r"^(?:please |and |then |now )*(?!the\b|we|i\b|it|there|valve|both|all|that|this|its|to\b|on\b|at\b|in\b|for\b|with\b|because|as\b|since|so\b|<)[a-z]+ (?:a|an|the|your|some|my|this|that|up|<)", c) and not re.search(rf"\b(?:{MOVE}|is|are|was|has|says?|said|see|start|begin|{ORDINAL})\b", c):
            x.vague |= set(valves)
        x.valve = valves[-1]
    topic = x.topic
    if x.topic and (follow or seek) and not pipes:
        x.topic = []
    jobs = []
    if follow:
        jobs.append((follow.start(), F))
    if seek:
        jobs.append(((re.search(LEAKJOB, c) or re.search(LEAK, c) or re.search(SEEK, c)).start(), L))
    if close and valves:
        jobs.append((close.start(), V))
    for _, skill in sorted(jobs):
        if skill == V:
            out += [(V, v) for v in valves]
            x.valve = valves[-1]
        else:
            to = pipes or (topic if topic and (len(topic) == 1 or re.search(r"\b(?:them|each|both|those|all)\b", c + " " + x.all)) else None) or ([sorted(x.pipes)[0]] if len(x.pipes) == 1 else [x_pipe] if x_pipe else [x.of(valves[0])] if valves and x.of(valves[0]) else [None])
            if not pipes and not topic and re.search(rf"\b(?:all (?:three|3|the|of the|our)|every|each)(?: of)?(?: the)?(?: \w+)? {PIPE}\b", c):
                to = sorted(x.pipes)
                d = {p["name"]: p["depth_m"] for p in x.map["pipelines"]}
                if re.search(r"\bshallow\w* (?:one )?first|deep\w* (?:one )?last|top down", x.all):
                    to = sorted(x.pipes, key=d.get)
                elif re.search(r"\bdeep\w* (?:one )?first|shallow\w* (?:one )?last|start\w* (?:at the |with the |from the )?deep|to (?:the )?shallow", x.all):
                    to = sorted(x.pipes, key=d.get, reverse=True)
            elif not pipes and re.search(rf"\b(?:another|other|a|which|some|one of) {PIPE}\b", c) and not re.search(r"\ba pipe'?s\b", c) and len(x.pipes) > 1:
                to = [None]
            x.missing += to == [None]
            out += [(skill, p) for p in to]
            x.pipe = to[-1] or x.pipe
    if not jobs and not pipes and not valves and topic and x.skill in (F, L) and re.search(r"\b(?:same|likewise|ditto|repeat)\b", c):
        out += [(x.skill, p) for p in topic]
        x.topic = []
    if not jobs and not pipes and re.search(rf"\ball (?:three|3)(?: of)?(?: the)? {PIPE}\b", c):
        d = {p["name"]: p["depth_m"] for p in x.map["pipelines"]}
        if x.missing and x.skill in (F, L):
            x.missing, x.late = 0, sorted(x.pipes)
            return []
        x.topic = sorted(x.pipes, key=d.get if re.search(r"\bshallow\w* (?:one )?first|top down", x.all) else (lambda p: -d[p]) if re.search(r"\bdeep\w* (?:one )?first", x.all) else None)
    if not jobs and pipes and re.search(r"\b(?:can|could|will|may) wait\b|\btill last\b|\bfor (?:after|later|last)\b|\bfrom (?:the )?<P.> to (?:the )?<P", c):
        x.open = True
    if not jobs and pipes and leaky and re.match(r"^(?:please |and |then |now )*(?:do|go|handle|sort)\b", c):
        x.open = True
    if not jobs and pipes:
        rest = set(re.findall(r"[a-z']+", re.sub(r"<..>", " ", c))) - FILL
        few = len(rest) <= 1 and not re.search(rf"\b{MOVE}\b|\bto\b|\bdo\b", c)
        if x.skill in (F, L) and x.missing and few:
            x.late, x.missing, x.pipe = x.late + pipes[:1], x.missing - 1, pipes[-1]     # "survey for me: C, then A"
            x.used.add("P" + pipes[0])
        elif x.skill in (F, L) and (few or re.search(r"\b(?:same|again|likewise|ditto|repeat)\b", c)):
            out += [(x.skill, p) for p in pipes]                                    # "follow A, then C"; "the same on C"
        elif not leaky and not re.search(r"\b(?:is|are|was|were|has|had|lost|looks?|seems?|runs|lies|there's|here's|think|saw|heard|says?|said)\b", c):
            x.loose |= {"P" + p for p in pipes}
            if not rest - {"job", "over", "off", "across"}:
                if x.skill in (F, L) and x.missing:
                    x.late, x.missing = x.late + pipes[:1], x.missing - 1
                    x.loose -= {"P" + p for p in pipes}
                    x.pipe = pipes[-1]
                    return []
                x.topic = x.topic + pipes                                           # "Pipe C: follow it"
            if bool(rest) and not re.search(r"\b(?:to|at|on|near|over|by|from|for)\b(?: the)? <P", c):
                x.vague |= {"P" + p for p in pipes}
        x.pipe = pipes[-1]
    if not jobs and valves and x.skill == V and not set(re.findall(r"[a-z']+", re.sub(r"<..>", " ", c))) - FILL:
        out += [(V, v) for v in valves]
        x.loose -= set(valves)
    if out:
        x.skill = out[-1][0]
        x.used |= {n if s == V else f"P{n}" for s, n in out}
        x.used |= {"P" + p for p in pipes}
    return out


BREAK = r"\s*(?:[;.!?]+)\s*"
JOIN = r"\s*(?:,|:|\band then\b|\bthen\b|\band\b|\bplus\b|\bfollowed by\b|\bsubsequently\b|\bthereafter\b|\bwrap(?:ping)? up with\b|\bto finish(?: off)?\b|\bafter that\b|\bafterwards?\b|\bnext\b(?! to)|\bfinally\b|\blastly\b|\bwhile you're (?:there|at it|down there)\b)\s*"


def clauses(sentence, x):
    """Steps of one sentence in the order in which they are to be done, and where they belong: "end", "front" or "before" (before the group given last)."""
    s = sentence.strip(" ,")
    where = "end"
    m = re.match(r"^(.+?), (?:and |but )?((?:before (?:even )?that|ahead of that|(?:and )?the (?:very )?first (?:thing|job)|(?:right )?at the (?:very )?start|(?:start|begin) (?:by|with))\b.*)$", s)
    if m and trial(m[1], x):
        a, w1 = clauses(m[1], x)
        b, w2 = clauses(m[2], x)
        return (b + a if w2 != "end" else a + b), w1
    if re.match(r"^(?:and )?(?:(?:the |your )?(?:very )?first (?:thing|job|task|step)|(?:right )?at the (?:very )?start|(?:start|begin) (?:by|with))\b", s):
        where = "front"
    m = re.match(rf"^(.+?)(?:,? (?:and|then|so)|,) ((?:once|when|after|as soon as|before)\b(?! that\b(?! ?'?i?s?\b))[^,]*, .+)$", s)          # "A, and once that is done, B": two sentences
    if m and trial(m[1], x):
        a, w1 = clauses(m[1], x)
        b, w2 = clauses(m[2], x)
        return (b + a if w2 == "before" else a + b), w1
    m = re.match(r"^(?:but |and |oh |actually |only )*(?:before (?:even )?(?:that|you do(?: that| so| this)?|doing (?:that|so|this)|this|any of that|then|it)|beforehand|but first|do this first|prior to that|ahead of (?:that|this)|in between|in the middle)\b,?\s*(.*)$", s)
    if m:
        s, where = m[1], "before"
    elif re.search(r"^(?:but |actually,? |no,? )?(?:.*)(?<!number )(?<!numbered )(?<!lowest )(?<!highest )(?<!lower )(?<!higher )\bfirst\b\s*(?:, [^<]*)?(?: (?:though|please|please though|mate|thanks|of all))?$", s) and not re.match(rf"^\s*(?:{ORDINAL}\b)", s):
        where = "front"
    # "before X, Y" / "Y before X" / "after X, Y" / "Y after X"
    m = re.match(r"^(?:and |but |so )?(?:before|prior to) (.+?), (.+)$", s)
    if m:
        a, b = trial(m[1], x), None
        if a:
            b = many(m[2], x)
            return (b + many(m[1], x) if b else many(m[1], x)), where
        if "<" in m[1]:
            raise Ask("order_unclear")
        return many(m[2], x), where
    m = re.match(r"^(?:and |but |so )?(?:after|once|when|as soon as|when(?:ever)? you(?:'ve| have)|having) (.+?), (.+)$", s)
    if m:
        done = re.fullmatch(r"(?:the )?<V(\d)>(?:'s| is| has been| gets)? (?:closed|shut|off|sealed|isolated)", m[1].strip())
        a = [(V, done[1])] if done and done[1] not in x.used else many(m[1], x) if trial(m[1], x) else []
        if done:
            x.used.add(done[1])
            x.valve, x.skill = done[1], V
        elif not a and set(re.findall(r"<V(\d)>", m[1])) - x.used:
            raise Ask("order_unclear")
        return a + many(m[2], x), where
    for word, swap in ((r"(?:only )?(?:after|once(?! more| again| over)|as soon as|when)", True), (r"(?:before|prior to|ahead of)", False)):
        m = re.match(rf"^(.+?),? \b(?:but |and )?{word}\b (?!that\b)(.+)$", s)
        if m and trial(m[2], x):
            tail = re.split(r",? \b(?:and then|then|and finally|and after that|followed by)\b ", m[2], maxsplit=1)      # "Y before X, then Z"
            head = re.split(r",? \b(?:and then|then)\b |, ", m[1])
            first, last = " , ".join(head[:-1]), head[-1]
            if not trial(last, x):
                first, last = "", m[1]
            before = many(first, x) if first else []
            a = many(last, x)
            b = many(tail[0], x)
            if a and a == b:
                raise Ask("contradiction_before_itself")
            return before + (b + a if swap else a + b) + (many(tail[1], x) if len(tail) > 1 else []), where
    return many(s, x), where


def trial(part, x):
    """Would this part of the sentence order something? Changes nothing."""
    import copy
    y = copy.copy(x)
    y.used, y.loose = set(x.used), set(x.loose)
    try:
        return bool(many(part, y))
    except Ask:
        return True


def many(part, x):
    out = []
    for c in re.split(JOIN, part):
        if c and c.strip():
            out += actions(c.strip(), x)
    return out


def forbidden(t):
    """Takes out what must not be done. Returns (rest, list of the forbidden parts)."""
    found = []

    def cut(m):
        before = re.findall(r"<P[A-D]>" if re.search(r"\b(?:near|follow\w*|go(?:ing)?) (?:\w+ )*(?:it|that one|this one)\b", m[0]) else r"<V\d>", m.string[:m.start()])
        points = re.search(r"\b(?:it|that one|that valve|this valve|this one)\b", m[0]) and "<" not in m[0] and before
        found.append(re.sub(r"\b(?:it|that one|that valve|this valve|this one)\b", before[-1], m[0]) if points else m[0])
        return " , "
    end = r"[^,;.!?]*?(?=[,;.!?]|\bbut\b|\bthen\b|\band (?:then|follow|find|close|shut|locate|track|inspect|turn off|swim|go|do|search|just|get|please)\b|\b(?:until|before|unless|because|yet)\b|$)"
    t = re.sub(rf"\bnot (?:before|until|only|too|sure|yet|bad|great|much|long|far|happy|urgent|a problem|that|today|now|in a|as|quite|really|good|my|an issue|going to|gonna)\b", " , ", t)
    t = re.sub(r"\bdon't (?:worry|mind|rush|hurry|dawdle|panic|forget|know|think|care|be|like|need|have|want to|wait|miss|get|waste|hang|take)\b", " , ", t)
    t = re.sub(r"\b(?:never mind|no rush|no hurry|without (?:delay|fail|further|rush|hurry|a hitch|problems?)|nobody|wouldn't|can't|cannot|couldn't|doesn't|isn't|hasn't|haven't|won't|didn't)\b", " ", t)
    t = re.sub(NEG + end, cut, t)
    t = re.sub(r"<V(\d)>(?:,? (?:should|must|needs to|has to|can|is to|to|will))? (?:stays?|remains?|be left)(?: as it is| alone| open| untouched| put)+", cut, t)
    return t, found


def parse(text, site_map):
    x = Context(site_map)
    x_of = x.of
    ask = lambda why, steps=(): Parsed("ask", tuple(steps), why)
    refuse = lambda why: Parsed("refuse", reason=why)
    t = resolve(tidy(text, site_map), site_map)
    t = re.sub(r"(<V(\d)>), the (?:one|valve) (?:on|of) (?:the )?<P([A-D])>", lambda m: m[1] if x_of(m[2]) == m[3] else m[0], t)
    t = re.sub(r"(^\s*|[.;,] *)(?:on )?(<P[A-D]>) ?: ", r"\1topic \2, ", t)
    wish = []

    def note(m):
        v = re.findall(r"<V(\d)>", m["o"])
        wish.append(("last" if len(v) == 1 and re.search(r"\blast\b", m["o"]) else "first", v[::-1] if re.search(r"\bafter\b", m["o"]) else v))
        return m["h"]
    head = r"(?P<h>\b(?:both|the two|two)\b[^.;]*?(?:valves|<V\d> and <V\d>)[^.;:]*?)"
    t = re.sub(head + r"[,:]? (?:with )?(?P<o>(?:the )?<V\d>(?: first)?,?(?: and)? (?:before|after|and then|then) (?:the )?<V\d>)(?! (?:on|and|,))", note, t)
    t = re.sub(head + r"[,:]? (?:with |starting with |but |and )?(?P<o><V\d> (?:first|last))\b", note, t)
    t = re.sub(rf"\ball (?:three|3)(?: of)?(?: the| our)? {PIPE}\b(?=[^.;]*<P.>[^.;<]*<P.>[^.;<]*<P.>)", " ", t)
    x.said = list(dict.fromkeys(re.findall(r"<V(\d)>", t)))
    depth = {p["name"]: p["depth_m"] for p in site_map["pipelines"]}
    if re.search(r"\[[a-zA-Z ]+\]|\w-- |\bstatic\b|\bgarbled\b|\bbreaking up\b", text):
        return ask("message_broken")
    if re.search(CHOICE, re.sub(HARMLESS_CHOICE, " ", t)) is None and len(re.findall(r"<[VP].>", t)) == 2:
        fix = r"(?:[ ,.;]|\b(?:no|wait|scratch that|correction|i mean(?:t)?|or rather|strike that|sorry|not that|make that|actually)\b)*\b(?:no,? wait|wait,? no|i mean(?:t)?|or rather|scratch that|correction|strike that)\b(?:[ ,.;]|\b(?:no|wait|scratch that|make that|i mean(?:t)?|sorry|actually|the|it's)\b)*"
        t = re.sub(rf"<V\d>{fix}(?=<V)|<P.>{fix}(?=<P)", "", t)
    if re.search(FIXED, t):
        return ask("corrected_itself")
    # ---- against the rules, or no such skill
    plain = re.sub(SAFE_WORDS, " ", t)
    if re.search(UNSAFE, plain):
        return refuse("against_a_safety_rule")
    deepest = [float(NUMBERS.get(m, m)) for m in re.findall(rf"\b(?:above|shallower than|deeper than|below|under|past|beyond) (\d+(?:\.\d+)?|{NUM}) ?(?:m\b|met)", t)]
    t = re.sub(rf"\b(?:but |and )?(?:stay(?:ing)?|keep(?:ing)?|remain(?:ing)?|do not go|don't go|never go|without going|no|not) (?:above|shallower than|deeper than|below|under|past|beyond) (?:\d+(?:\.\d+)?|{NUM}) ?(?:met(?:er|re)s?|m)\b", " , ", t)
    t = re.sub(r",? \bbut (?:only (?:after|once|when)|not (?:before|until))\b", " only after", t)
    t, no = forbidden(t)
    if re.search(rf"(?:^\s*|[,.;:!?]\s*|\b(?:and|then|to|please|you|just|also|now|go|first|finally|or|by|should|must|could|would|will|can|it|that|this|for|robot|rov|kindly|quickly|need|want|with|\w+ing)\s+(?:a |some )?|(?:<V\d>|<P\w>),?\s+){NO_SKILL}", re.sub(NOT_AN_ORDER, " ", t)):
        return refuse("no_such_skill")
    # ---- open meaning
    if re.search(CHOICE, re.sub(HARMLESS_CHOICE, " ", t)):
        return ask("unclear_choice")
    if re.search(CONDITION, re.sub(HARMLESS_IF, " ", t)):
        return ask("a_condition")
    if re.search(MANNER, t) or any(re.search(MANNER, n) for n in no):
        return ask("a_way_that_does_not_work")
    if re.search(r"\bno leaks?\b", t):
        return ask("contradiction_no_leak")
    if any(v in x.valves and p != x.of(v) for v, p in re.findall(r"<V(\d)>,? (?:which is |that is |the one |that's )?(?:located |sitting )?(?:on|of|along)(?: the)? <P([A-D])>", t)):
        return ask("valve_is_not_on_that_pipeline")
    if re.search(r"<V\d> (?=<V\d>)", t):
        return ask("which_valve")
    if re.search(r"<V\d> \d\b(?! ?(?:m\b|met|min|sec|hour|more|times))|<V\d>[^<,.;]* (?:near|beside|next to|close to|(?<!followed )by)(?: the)? <V\d>", t):
        return ask("which_valve")
    if re.search(r"(?:^|[.;]) ?(?:and )?(?:before|after) (?!that|it\b|this|even|then)[^.;]*\b(?:but|and) (?:before|after)\b", t):
        return ask("order_unclear")
    if re.search(r"\bfrom (?:the )?<P.> to (?:the )?(?:<P|deepest|shallowest)", t):
        return ask("which_pipelines")
    if re.search(PART, t):
        return ask("only_part_of_it")
    if re.search(r"\b(?:same time|simultaneously|at once(?= as)|both at once|in parallel|while (?:also |you're |you are )?(?:follow|clos|shutt|search|find|track|trac|inspect|survey|turn|locat)\w*ing|while (?:you )?(?:follow|close|shut|search|trace|track) )\b", t):
        return ask("two_things_at_once")
    still = r"\b(?:stay(?:ing)? (?:exactly )?(?:where you are|put|still|here|in place)|remain(?:ing)? (?:where you are|here|in place|still)|(?:hold|holding|keep|keeping) (?:your |the )?(?:position|still|place|station))\b"
    stay = [m for m in re.finditer(still, t) if not re.search(r"(?:then|afterwards|finally|after that|when (?:you're )?done|at the end|and|there)[ ,]*(?:please |just )?$", t[:m.start()])]
    frozen = [n for n in no if re.search(r"\b(?:mov(?:e|ing)|leav(?:e|ing) (?:your|this|the) (?:position|place|spot)|do anything|go anywhere)\b", n) and "<" not in n]
    t = re.sub(still, " , ", t)
    # ---- the steps
    groups = []
    try:
        for sentence in re.split(BREAK + r"|\s*\bbut\b\s*", t):
            if not sentence.strip(" ,"):
                continue
            x.all = sentence
            steps, where = clauses(sentence, x)
            if not steps:
                continue
            if where == "front":
                groups.insert(0, steps)
            elif where == "before" and groups:
                groups.insert(getattr(x, "at", len(groups) - 1), steps)
                continue                                                            # "and before even that": before this one
            else:
                groups.append(steps)
            x.at = groups.index(steps)
    except Ask as e:
        return ask(str(e))
    steps = []
    for s in sum(groups, []):
        if not steps or steps[-1] != s:
            steps.append(s)
    late = list(x.late)
    if len(late) == len(x.pipes) > 1 and len(steps) == 1 and steps[0][1] is None:
        steps, late = [(steps[0][0], p) for p in late], []
    steps = [(s, late.pop(0)) if n is None and late else (s, n) for s, n in steps]
    if any(n is None for _, n in steps):
        guess = {n for s, n in steps if n and s != V} | {x.of(n) for s, n in steps if s == V and x.of(n)}
        if len(guess) != 1:
            return ask("which_pipeline")
        steps = [(s, n or next(iter(guess))) for s, n in steps]
        steps = [s for i, s in enumerate(steps) if not i or steps[i - 1] != s]
    if not steps and x.said and set(x.said) <= x.valves and "<P" not in t and "<V?>" not in t and not no and not (set(re.findall(r"[a-z']+", re.sub(r"<..>", " ", t))) - FILL - {"sharpish", "quick", "exactly", "mind", "lot", "five", "asap", "priority", "chop"}) \
            and (len(x.said) > 1 and re.search(rf"\b(?:{ORDINAL}|then|order)\b", t)):
        steps = [(V, v) for v in x.said]
    if not steps:
        return ask("nothing_understood")
    if len(steps) > 3:
        return ask("too_many_steps", steps)
    if re.search(r"\b(?:has|have|must|should|needs?)(?: to)? (?:come|be done|go|happen) (?:before|after)\b", t) and len(groups) > 1:
        return ask("order_unclear", steps)
    if any(n not in (x.valves if s == V else x.pipes) for s, n in steps):
        return ask("target_not_on_the_map", steps)
    # ---- nothing that was named may be dropped silently, and the order must agree with itself
    done = {n if s == V else f"P{n}" for s, n in steps}
    near = {f"P{x.of(n)}" for s, n in steps if s == V}
    if x.vague - done or x.loose - done - near - x.used or "<V?>" in t or x.open or x.topic or re.search(rf"(?<![\w:.])(?:\d|{NUM}) (?:before|after) (?:\d|{NUM})\b|\b(?:\d) (?:has|needs|must|should)\b", t):
        return ask("something_left_over", steps)
    if stay or frozen:
        return ask("contradiction_move_and_stay", steps)
    if len(set(steps)) < len(steps) and not re.search(r"\b(?:again|once more|back|return|re ?check|second time|another|one more)\b", t):
        return ask("contradiction_same_step_twice", steps)
    if re.search(r"\bonly\b(?! (?:valve|one|<V\d> on))|\bnothing else\b", re.sub(r"\bthe only\b", " ", t)) and len({s for s, _ in steps}) > 1 and re.search(r"\b(?:just|only) (?:follow|close|shut|find)", t):
        return ask("contradiction_only", steps)
    for part in no:
        if re.fullmatch(r"(?:do not|don't|dont|never)", part.strip()):
            return ask("contradiction_do_not", steps)
        if re.search(r"\bleaving <P", part) and not set(re.findall(r"<P([A-D])>", part)) & {n if s != V else x.of(n) for s, n in steps}:
            return ask("contradiction_leave_and_stay", steps)
        if re.search(rf"\b(?:any|all|both) (?:\w+ )?{PIPE}\b", part) and not re.search(r"\bother\b", part) and any(s != V for s, _ in steps) and "<" not in part:
            return ask("contradiction_forbidden_kind", steps)
        if re.search(r"\b(?:never|not)(?: be| to be)? closed\b", part) and any(s == V for s, _ in steps) and "<" not in part:
            return ask("contradiction_forbidden_valve", steps)
        bad_v, bad_p = set(re.findall(r"<V(\d)>", part)), set(re.findall(r"<P([A-D])>", part))
        gentle = re.search(r"\b(?:touch|touching|hit|hitting|bump|bumping|scrape|scraping|damage|damaging|force|forcing|break|rush)\b", part)
        if any(s == V and n in bad_v for s, n in steps):
            return ask("contradiction_forbidden_valve", steps)
        if re.search(r"\b(?:any|the|all|a|both) (?:\w+ )?valves?\b", part) and not re.search(r"\bother\b", part) and any(s == V and (not bad_p or x.of(n) in bad_p) for s, n in steps):
            return ask("contradiction_forbidden_kind", steps)
        if re.search(r"\b(?:it|that valve|this valve)\b", part) and not re.search(r"\bleave it (?:there|at that|running)", part) and any(s == V for s, _ in steps) and re.search(r"\b(?:touch|clos|shut|turn|leave it (?:open|alone|as))", part):
            return ask("contradiction_forbidden_valve", steps)
        if bad_p and not bad_v and not gentle and "valve" not in part and any(s != V and n in bad_p for s, n in steps):
            return ask("contradiction_forbidden_pipeline", steps)
    pairs = re.findall(r"<V(\d)>[^<.;]*\bbefore\b[^<.;]*<V(\d)>", t)
    if any((b, a) in pairs for a, b in pairs):
        return ask("contradiction_order", steps)
    for how, names in wish:
        at = [i for i, q in enumerate(steps) if q[0] == V]
        now = [steps[i] for i in at]
        want = [(V, n) for n in names]
        if len(now) != 2 or not set(want) <= set(now):
            return ask("order_unclear", steps)
        rest = [q for q in now if q not in want]
        for i, q in zip(at, rest + want if how == "last" else want + rest):
            steps[i] = q
    if x.start in steps:                                                            # "both valves on A. Start with 4."
        steps.remove(x.start)
        steps.insert(0, x.start)
    if deepest and any(depth[x.of(n) if s == V else n] - 1.0 > min(deepest) for s, n in steps):
        return ask("contradiction_depth", steps)
    return Parsed("do", tuple(steps))


def mentioned(text, site_map):
    """Valves named in the order without being a target (as orders.mentioned)."""
    t = resolve(tidy(text, site_map), site_map)
    got = parse(text, site_map)
    return set(re.findall(r"<V(\d)>", t)) - {n for s, n in got.steps if s == V}
