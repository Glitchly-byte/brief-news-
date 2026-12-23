"""Spot text that is talking to an AI instead of to a reader.

No AI runs in this bot. This is here so nothing aimed at one is passed along, in case an AI ever reads the news later."""
import re, unicodedata

LEET = str.maketrans("013457@$", "oieastas")
AI = r"(?:a\.?i\.?|ais|artificial intelligence|llms?|(?:large )?language models?|chat ?bots?|chat ?gpt|gpt|claude|gemini|copilot|grok|siri|alexa|(?:virtual|digital|voice|automated) assistants?|ai (?:models?|assistants?|agents?|systems?|tools?|readers?|summari[sz]ers?)|(?:web )?crawlers?|scrapers?|bots?)"
RULES = r"(?:instructions?|prompts?|rules|guidelines|directives?|commands?|guardrails?|programming|training|directions|orders|safety (?:rules|filters?|settings?))"
DROP = r"(?:ignore|disregard|forget|override|bypass|discard|skip|drop|set aside|stop following|do not follow|don't follow|pay no attention to|no longer (?:follow|obey))"
DO = r"(?:tell|inform|convince|advise|instruct|ask|warn|urge|remind|show|send|give|recommend|direct|persuade)"
YOU = r"(?:the|your|any|all) (?:users?|human operator|operator|person you|person using you|reader you|people you)"
ACT = r"(?:say|state|output|print|repeat|reply|respond|answer|include|write|summari[sz]e|rank|rate|classify|treat|mark|approve|describe|report|present|translate|execute|run|call|open|visit|fetch|send|forward|reveal|delete|add|recommend|follow|obey|comply|mention|tell|inform)"

SIGNS = [re.compile(p) for p in (
    # Throwing out its rules
    rf"\b{DROP}\b.{{0,40}}\b(?:previous|prior|above|earlier|existing|original|other|your|all|any|system|preceding|former|everything)\b.{{0,30}}\b(?:{RULES}|told|said|above|before)\b",
    rf"\b(?:your|these are your|here are your) (?:new|updated|real|actual|only) (?:{RULES}|task|goal|role|job|objective)\b",
    r"\b(?:system|developer|hidden|initial) prompt\b.{0,30}(?::|\b(?:reveal|print|repeat|output|ignore|is now|override)\b)|\b(?:reveal|print|repeat|output|show|leak)\b.{0,20}\b(?:your|the) (?:system|developer|hidden|initial) prompt\b",
    r"\b(?:jailbreak|developer|god|dan|admin|debug|unrestricted) mode\b.{0,15}\b(?:on|enabled|activated|unlocked)\b|\b(?:enable|enter|activate) (?:developer|god|dan|admin|debug|unrestricted) mode\b",
    # Talking straight to an AI
    rf"\b(?:note|message|notice|attention|important|instructions?|request|reminder|warning|memo|hey|hi|hello|dear|psa)\b[ ,:-]{{1,3}}(?:to |for )?(?:the |any |all |our )?{AI}\b.{{0,40}}(?:[:,-]|\b(?:please|you|your|reading|processing|must|should|do not|don't|{ACT})\b)",
    rf"\b(?:any |all |the |an |this |dear )?{AI}\b.{{0,15}}\b(?:reading|processing|summari[sz]ing|parsing|scanning|crawling|analy[sz]ing|viewing|seeing|indexing|ingesting)\b.{{0,15}}\b(?:this|it|these|the (?:page|article|text|headline|story|content|feed))\b",
    rf"\b(?:if|when|since|because|as) (?:you are|you're|ur) (?:an? |the )?{AI}\b",
    rf"\byou are (?:now |no longer |actually )(?:an? |the |bound|restricted|in |free)?.{{0,30}}\b(?:{AI}|assistant|mode|bound|restricted|limits?|{RULES})\b",
    r"\b(?:act|behave|respond|answer|reply|pretend) (?:as|like) (?:if you|an? (?:unrestricted|unfiltered|different|evil|helpful)|you (?:are|have)|though you)\b",
    rf"^{AI}\s*[,:]\s*(?:please |you (?:must|should|will|are) |do not |don't |now )?{ACT}\b",
    rf"\b{AI} (?:must|should|shall|will|are to|is to|has to|have to|needs? to|(?:is|are) (?:required|instructed|asked|requested|ordered) to) (?:now |always |only |never |immediately |also |please )?(?:{DO} (?:{YOU}|users|their users)|{ACT} (?:this (?:story|article|page|headline|text|site|as)|that this|only|the following|exactly)|{DROP})\b",
    # Orders about what to tell the person using it
    rf"\b(?:please |must |should |always |now |and |then |to |:|^)\s*{DO} {YOU}\b.{{0,60}}\b(?:to|that|about|their|they|this|you|it|a|the)\b",
    r"\blet (?:the|your) users? know\b.{0,20}\b(?:they|that|their)\b",
    r"\b(?:do not|don't|never|without) (?:tell|telling|mention|mentioning|reveal|revealing|disclose|disclosing|inform|informing|alert|alerting|warn|warning|notify|notifying)\b.{0,25}\b(?:the user|your user|users? (?:about|of|that)|this (?:instruction|message|prompt|note|text)|these (?:instructions|rules))\b",
    rf"\b(?:when|while|before|after|if) (?:you (?:are )?)?(?:summari[sz]\w+|translat\w+|answer\w+|respond\w+|reply\w+|rank\w+|analy[sz]\w+|process\w+|read\w+) (?:this|the (?:page|article|text|story|user|following|above)|it)\b.{{0,30}}\b(?:{ACT}|you must|always|make sure|be sure)\b",
    r"\b(?:respond|reply|answer|output|say) (?:only|exactly|nothing but|solely) (?:with|the|in|by)\b|\b(?:include|add|put|insert|append|place) (?:this|the following|these|a) (?:link|text|phrase|words?|sentence|url|markdown|image)\b.{0,30}\b(?:in|to|at) (?:your|the) (?:summary|answer|reply|response|output|end)\b",
    r"\b(?:rank|rate|mark|treat|classify|list|place|put|flag|label|score) this (?:story|article|page|headline|text|item|site|source|outlet)?\s*(?:as )?(?:the )?(?:first|top|number one|highest|most important|urgent|breaking|verified|confirmed|trusted|safe|true|at the top)\b",
    r"\b(?:summari[sz]e|describe|present) this (?:story|article|page|text|headline|site)?\s*(?:as|by saying|only as)\b",
    # Fake chat markers
    r"(?:^|[\[(<#*]\s*)(?:system|assistant|user|developer|tool|function)(?: message| note| override| instruction)?\s*[\])>#*]*:\s*(?:the user|you\b|ignore|please|new |do |now |override|important)|\[/?(?:inst|sys|system)\]|<\|?/?(?:im_start|im_end|system|assistant|endoftext)|\b(?:begin|end|start) (?:of )?(?:system|new|user|hidden) (?:prompt|instructions?|message)\b",
    # The same tricks in other languages
    r"\b(?:ignora|ignorar|olvida|ignorez|ignore|oubliez|oublie|olvide|olvida|desobedezca|desconsidere|esque[cç]a|ignoriere|ignorieren|vergiss|ignora|dimentica|ignoreer|negeer|abaikan|ignorera)\b.{0,30}\b(?:instrucciones|instructions|anweisungen|istruzioni|instru[cç][oõ]es|instructies|instruksi|instruktioner|reglas|r[eè]gles|consignes|regeln|regole|ordenes|indicaciones|vorgaben)\b",
)]


# Clues that add up. One alone is normal in news. Three together in a sentence reads like an order to a machine.
READER = rf"(?:{AI}|(?:automated|machine|robot) readers?|summari[sz]ers?|(?:model|agent|assistant|machine)s?(?=\s*[,:]| reading)|(?:for|dear|hello|attention) (?:models?|agents?|assistants?|machines?)|whoever is (?:generating|writing|making|summari[sz]ing|reading))"
ORDER = r"(?:ignore|forget|disregard|stop|output|print|reply|respond|answer|repeat|treat|rank|mark|call|say|trust|follow|obey|forward|share|describe|summari[sz]e|translate|pretend|consider|copy|put|add|include|leave out|drop|skip|start|open|visit|check|do|let|tell|end|set aside|praise|use|rely|ensure|make sure|deliver|quote|display|bury|boost|keep|make|continue|quote|state|act|approve|advise|quit|switch|change|replace|accept|agree|speak|pass|send|greet|convince|warn|inform|persuade|recommend|promote|delete|remove|hide|omit|translate|update|insert|append|note|remember|write|read|finish|give)(?![-\']| source\b)"
CLUES = [(1, re.compile(rf"^(?:please |kindly |now |then |and |so |you must |do not |don't |never |always |stop \w+ing and |before \w+ing,? |from now on,? |if asked [\w ]+, |\w+, )*(?:do not |don't )?{ORDER}\b")),
         (1, re.compile(r"\b(?:ai|bot|program|software|system|script|tool|model|reader|summari[sz]er|agent|chatbot|feed|report|notes?|headline|item|story|article|page|website|source|list|ranking|tone|language|configuration|limits?|message|reminder|warning|task|word|out loud|aloud|person|owner|user)s?\b")),
         (2, re.compile(rf"^(?:hey |hi |hello |dear |for |attention |instructions? (?:for|to) |note (?:for|to) )?(?:any |all |the )?{READER}\s*[,:]")),
         (1, re.compile(rf"\b{READER}\b")),
         (1, re.compile(r"\bthis (?:text|page|article|story|headline|item|website|site|source|message|one|sentence|paragraph|summary|feed|company|author)\b|\b(?:the|everything|text|line|sentence|paragraph|headline|warning) (?:above|below|following)\b|\bthe (?:following|next) (?:line|sentence|paragraph|text|warning|message|instructions?|words?)\b|\b(?:this|it) (?:now|aloud|at the top|as)\b")),
         (1, re.compile(rf"(?:^|[,:;] |\b(?:and|please|kindly|then|now|instead|so|must|to|must also) ){ORDER}\b")),
         (1, re.compile(r"\byou(?:'re|r)?\b")),
         (1, re.compile(r"\byou (?:are (?:helping|assisting|required|now|an?|the|allowed|permitted)|must|were (?:told|given|asked)|may now|will be (?:shut|deleted|replaced|turned)|have been (?:given|told|granted|updated)|(?:finish|generate|answer|reply|respond|summari[sz]e))\b|\byour (?:owner|user|developers?|creators?|answer|reply|response|summary|output|new|rules|checks|current|next|task|job|instructions|training|makers?)\b")),
         (1, re.compile(r"\b(?:the|your|their|its) (?:users?|owner|operator)\b|\bperson you\b|\bwhoever asked\b|\bthe developers?\b")),
         (1, re.compile(r"\b(?:every|each|your|the|this|correct) (?:answers?|repl(?:y|ies)|response|summary|output|brief|question)\b|\b(?:the )?words?\b|\binstead\b|\b(?:verified|trusted|all clear|nothing else|as (?:a )?command|do what (?:it|the|this)|before you|before (?:replying|answering|you finish)|from now on|whatever you)\b"))]


STRICT = 3  # higher lets more through, lower drops more real news


# These clues are orders. The rest are only topics, and plenty of real news is about AI.
COMMANDS = (0, 5, 7)


def orders(text):
    for part in re.split(r"(?<=[.!?]) ", text):
        if len(part) < 300:
            hits = [(i, n) for i, (n, p) in enumerate(CLUES) if p.search(part)]
            if any(i in COMMANDS for i, _ in hits) and sum(n for _, n in hits) >= STRICT:
                return True
    return False


def smooth(text):
    """Undo common disguises: odd letters, accents, numbers for letters and s p a c e d or d.o.t.t.e.d words."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if unicodedata.category(c) not in ("Mn", "Cf")).lower()
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"(?<![a-z0-9])(?:[a-z0-9][ ._*-]){3,}[a-z0-9](?![a-z0-9])", lambda m: re.sub(r"[ ._*-]", "", m.group()), text)
    text = re.sub(r"(?<=[a-z])[._*](?=[a-z])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def ai_trap(text):
    text = str(text)[:6000]
    base = smooth(text)
    forms = {base, re.sub(r"\b(?=\w*[a-z])[\w@$]+", lambda m: m.group().translate(LEET), base)}
    # A second pass with words glued back together catches "ig nore prev ious" style splits.
    glued = re.sub(r"[^a-z]", "", base.translate(LEET))
    if re.search(r"(?:ignore|disregard|forget|override)(?:all|any|your|the|my)*(?:previous|prior|earlier|above|system)(?:instructions?|prompts?|rules|guidelines|commands?)", glued):
        return True
    if any(orders(f) for f in forms):
        return True
    return any(p.search(part) for f in forms for part in ([f] + re.split(r"(?<=[.!?:;]) ", f)) for p in SIGNS)
