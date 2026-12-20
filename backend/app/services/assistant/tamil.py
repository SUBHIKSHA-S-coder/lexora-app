"""
app/services/assistant/tamil.py
Tamil for the assistant, without a translation service (nothing leaves the machine):

  to_english(message)  Tamil words in a question (typed or spoken) -> the English words the rule-based intents
                       look for, so "நிராகரிக்கப்பட்ட ஆவணங்கள் காட்டு" works like "show rejected documents".
                       Document references (INV-2025-10482) and numbers are kept as they are.
  to_tamil(reply)      the assistant's fixed sentences and words -> Tamil. Text that comes from a document or a
                       policy rule (a reason such as "Amount ... is above the limit", a reviewer's note) stays in
                       English, because it is the exact recorded wording.
"""
import re

TAMIL = re.compile(r"[஀-௿]")

# Tamil (and Tanglish) word stems -> English intent words. A word is matched by its beginning, because Tamil adds
# endings ("ஆவணங்களை", "ஆவணத்தின்"); the first stem that fits wins, so longer stems come first.
_IN = [
    (("எத்தனை", "evvalavu", "ethanai"), "how many"),
    (("ஏன்", "yen"), "why"),
    (("நிலுவை", "காத்திருக்"), "pending"),
    (("நிராகரி",), "rejected"),
    (("அங்கீகரி", "ஒப்புதல்"), "approved"),
    (("மதிப்பாய்வு",), "review"),
    (("சுருக்க",), "summary"),
    (("சமீபத்திய", "புதிய"), "recent"),
    (("பதிவேற்ற", "அப்லோட்"), "upload"),
    (("ஆவண", "கோப்பு", "டாக்குமெண்ட்"), "documents"),
    (("விலைப்பட்டியல்", "இன்வாய்ஸ்", "பில்"), "invoices"),
    (("ஒப்பந்த",), "contracts"),
    (("விடுப்பு", "லீவ்"), "leave"),
    (("அறிக்கை", "ரிப்போர்ட்"), "reports"),
    (("மின்னஞ்சல்", "இமெயில்"), "emails"),
    (("நிலை", "ஸ்டேட்டஸ்"), "status of"),
    (("காட்டு", "காண்பி", "பட்டியல்"), "show"),
    (("உதவி",), "help"),
    (("வணக்கம்",), "hello"),
    (("நன்றி",), "thanks"),
    (("எனது", "என்னுடைய"), "my"),
]
_HOW_WORKS = re.compile(r"எப்படி\s+(வேலை|செயல்)")
_HOW_UPLOAD = re.compile(r"எப்படி\s+பதிவேற்ற|பதிவேற்றுவது\s+எப்படி")


def to_english(message: str) -> str:
    """Tamil words in the message replaced by the English words the intents use; references, numbers and any
    English words are kept."""
    if not TAMIL.search(message) and not re.search(r"\b(evvalavu|ethanai|yen)\b", message, re.I):
        return message
    if _HOW_WORKS.search(message):
        return "how does the workflow work"
    if _HOW_UPLOAD.search(message):
        return "how do i upload"
    words = []
    for tok in message.split():
        core = tok.strip("?.!,;:")
        en = next((e for stems, e in _IN if core.lower().startswith(stems)), None)
        words.append(en if en else tok)
    return " ".join(words)


# Whole sentences and recurring parts of the assistant's replies -> Tamil. Applied in order.
_OUT = [
    ("Hello! How can I help you today?", "வணக்கம்! இன்று நான் உங்களுக்கு எப்படி உதவலாம்?"),
    ("Hey! What would you like to know?", "வணக்கம்! என்ன தெரிந்துகொள்ள விரும்புகிறீர்கள்?"),
    ("You're welcome! Is there anything else I can help you with?", "மகிழ்ச்சி! வேறு ஏதாவது உதவி வேண்டுமா?"),
    ("Goodbye! Come back any time you need to check a document.", "நன்றி! ஒரு ஆவணத்தைப் பார்க்க எப்போது வேண்டுமானாலும் வாருங்கள்."),
    ("Type a question, for example 'show pending documents'.", "ஒரு கேள்வியைத் தட்டச்சு செய்யுங்கள், எ.கா. 'நிலுவை ஆவணங்கள் காட்டு'."),
    (re.compile(r"Sorry, I didn't understand that\..*", re.S),
     "மன்னிக்கவும், புரியவில்லை. ஒரு ஆவணத்தின் நிலை, நிலுவை அல்லது அங்கீகரிக்கப்பட்ட ஆவணங்கள், சமீபத்திய பதிவேற்றங்கள் அல்லது சுருக்கம் பற்றிக் கேளுங்கள்."),
    ("I can only look things up. Approving, rejecting or changing a document is done by an authorised reviewer in "
     "Workflow & approvals, and every decision is recorded with their name.",
     "நான் தகவல்களைக் காட்ட மட்டுமே முடியும். ஒரு ஆவணத்தை அங்கீகரிப்பது அல்லது நிராகரிப்பது அதிகாரம் பெற்ற மதிப்பாய்வாளரால் "
     "'Workflow & approvals' பக்கத்தில் செய்யப்படும்; ஒவ்வொரு முடிவும் அவர் பெயருடன் பதிவாகும்."),
    ("The decision comes from the business rules. If a detail in the document is wrong, upload a corrected document; "
     "if you think a rule was applied wrongly, ask your manager or an administrator.",
     "இந்த முடிவு வணிக விதிகளின்படி எடுக்கப்பட்டது. ஆவணத்தில் ஒரு விவரம் தவறாக இருந்தால், திருத்திய ஆவணத்தைப் பதிவேற்றுங்கள்; "
     "விதி தவறாகப் பயன்படுத்தப்பட்டதாக நினைத்தால், உங்கள் மேலாளர் அல்லது நிர்வாகியிடம் கேளுங்கள்."),
    ("The most recently uploaded documents:", "சமீபத்தில் பதிவேற்றிய ஆவணங்கள்:"),
    ("Nothing has been uploaded yet.", "இன்னும் எதுவும் பதிவேற்றப்படவில்லை."),
    ("There are no documents yet. Upload one from your dashboard to start.", "இன்னும் ஆவணங்கள் இல்லை. தொடங்க உங்கள் டாஷ்போர்டில் ஒன்றைப் பதிவேற்றுங்கள்."),
    ("None of your documents are waiting for approval right now.", "உங்கள் ஆவணங்கள் எதுவும் இப்போது ஒப்புதலுக்காகக் காத்திருக்கவில்லை."),
    ("Which document do you mean? Give me its reference, for example 'why was INV-2024-10012 escalated?'.",
     "எந்த ஆவணம்? அதன் எண்ணைக் கொடுங்கள், எ.கா. 'INV-2024-10012 ஏன்?'."),
    ("Which one? The last answer listed", "எது? கடைசி பதிலில் இருந்தவை:"),
    # parts of sentences
    (" is waiting to be processed", " செயலாக்கத்திற்காகக் காத்திருக்கிறது"),
    (" is being processed by the agents", " முகவர்களால் செயலாக்கப்படுகிறது"),
    (" is waiting for an authorised reviewer", " அதிகாரம் பெற்ற மதிப்பாய்வாளருக்காகக் காத்திருக்கிறது"),
    (" was approved by the AI agents", " AI முகவர்களால் அங்கீகரிக்கப்பட்டது"),
    (" was rejected by the AI agents", " AI முகவர்களால் நிராகரிக்கப்பட்டது"),
    (re.compile(r" was approved by ([^.\n]+)"), r" \1 அவர்களால் அங்கீகரிக்கப்பட்டது"),
    (re.compile(r" was rejected by ([^.\n]+)"), r" \1 அவர்களால் நிராகரிக்கப்பட்டது"),
    (re.compile(r" and forwarded to ([^.\n]+)"), r", \1 க்கு அனுப்பப்பட்டது"),
    ("Reasons:", "காரணங்கள்:"), ("Reason:", "காரணம்:"), ("Reviewer note:", "மதிப்பாய்வாளர் குறிப்பு:"),
    ("Risk score:", "அபாய மதிப்பெண்:"),
    (re.compile(r"It needs a decision by a ([\w ]+) or above\."), r"இதற்கு \1 அல்லது அதற்கு மேற்பட்டவரின் முடிவு தேவை."),
    (re.compile(r"I can't find (\S+) among the documents you have access to\."), r"உங்களுக்கு அனுமதி உள்ள ஆவணங்களில் \1 இல்லை."),
    (re.compile(r"There (?:is|are) (\d+) ([\w -]+)\."), r"\2: \1."),
    (re.compile(r"There are no ([\w -]+) right now\."), r"இப்போது \1 எதுவும் இல்லை."),
    (re.compile(r"No documents are ([\w ]+) right now\."), r"இப்போது \1 ஆவணங்கள் எதுவும் இல்லை."),
    (" rejected documents", " நிராகரிக்கப்பட்ட ஆவணங்கள்"), (" rejected document", " நிராகரிக்கப்பட்ட ஆவணம்"),
    (" approved documents", " அங்கீகரிக்கப்பட்ட ஆவணங்கள்"), (" approved document", " அங்கீகரிக்கப்பட்ட ஆவணம்"),
    (" escalated documents", " மதிப்பாய்வுக்கு அனுப்பப்பட்ட ஆவணங்கள்"), (" escalated document", " மதிப்பாய்வுக்கு அனுப்பப்பட்ட ஆவணம்"),
    (" - the latest 6", " - சமீபத்திய 6"), ("The latest 6:", "சமீபத்திய 6:"),
    (" waiting for review", " மதிப்பாய்வுக்குக் காத்திருக்கிறது"), (" in progress", " செயலாக்கத்தில்"),
    (" approved", " அங்கீகரிக்கப்பட்டது"), (" rejected", " நிராகரிக்கப்பட்டது"),
    (" waiting for approval", " ஒப்புதலுக்குக் காத்திருக்கின்றன"),
    (" awaiting approval", " ஒப்புதலுக்குக் காத்திருக்கின்றன"),
    (" uploaded today", " இன்று பதிவேற்றப்பட்டன"), (" uploaded yesterday", " நேற்று பதிவேற்றப்பட்டன"),
    (" uploaded this week", " இந்த வாரம் பதிவேற்றப்பட்டன"), (" uploaded last week", " கடந்த வாரம் பதிவேற்றப்பட்டன"),
    (" uploaded this month", " இந்த மாதம் பதிவேற்றப்பட்டன"), (" uploaded last month", " கடந்த மாதம் பதிவேற்றப்பட்டன"),
    (re.compile(r" uploaded in the last (\d+) days?"), r" கடந்த \1 நாட்களில் பதிவேற்றப்பட்டன"),
    (" of yours", " (உங்களுடையவை)"), (" you have uploaded", " (நீங்கள் பதிவேற்றியவை)"), (" in the system", " (அமைப்பில்)"),
    (" you and your department can see", " (நீங்களும் உங்கள் துறையும் பார்க்கக்கூடியவை)"),
    (" documents", " ஆவணங்கள்"), (" document", " ஆவணம்"),
    ("(invoice)", "(விலைப்பட்டியல்)"), ("(contract)", "(ஒப்பந்தம்)"), ("(leave application)", "(விடுப்பு விண்ணப்பம்)"),
    ("(e-mail)", "(மின்னஞ்சல்)"), ("(report)", "(அறிக்கை)"),
    (" invoices", " விலைப்பட்டியல்கள்"), (" contracts", " ஒப்பந்தங்கள்"), (" leave applications", " விடுப்பு விண்ணப்பங்கள்"),
    (" document is ", " ஆவணம் "), (" documents are ", " ஆவணங்கள் "),
]

# the quick-question chips; clicking one sends this Tamil text, which to_english() maps back
SUGGESTIONS = {
    "Show pending documents": "நிலுவை ஆவணங்கள் காட்டு",
    "Show rejected documents": "நிராகரிக்கப்பட்ட ஆவணங்கள் காட்டு",
    "Show approved documents": "அங்கீகரிக்கப்பட்ட ஆவணங்கள் காட்டு",
    "Recently uploaded": "சமீபத்திய ஆவணங்கள்",
    "Summary": "சுருக்கம்",
    "Help": "உதவி",
    "How do I upload?": "எப்படி பதிவேற்றுவது?",
    "How does the workflow work?": "எப்படி வேலை செய்கிறது?",
    "Why was it escalated?": "ஏன்?",
}


def _translate(line: str) -> str:
    for src, dst in _OUT:
        line = src.sub(dst, line) if isinstance(src, re.Pattern) else line.replace(src, dst)
    return line


def to_tamil(text: str) -> str:
    """Translate the assistant's own wording. Recorded wording stays exact: a bullet line (a rule's reason), the
    text after "Reason:" and a reviewer's note are not changed."""
    out = []
    for line in text.split("\n"):
        if line.startswith("• "):
            out.append(line)
            continue
        m = re.match(r"(Reason:|Reviewer note:)\s*(.*)", line)
        out.append(_translate(m.group(1)) + " " + m.group(2) if m else _translate(line))
    return "\n".join(out)


def suggestions_to_tamil(items: list[str]) -> list[str]:
    out = []
    for s in items:
        m = re.match(r"Why (?:was )?([A-Z]{2,4}-[\w-]+)", s)
        out.append(SUGGESTIONS.get(s) or (f"{m.group(1)} ஏன்?" if m else s))
    return out
