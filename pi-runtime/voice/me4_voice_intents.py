"""Resolve voice controls and identify explicit requests for document evidence."""
from enum import StrEnum
import re


class VoiceAction(StrEnum):
    MIC_CHECK = "voice.mic_check"
    CONVERSATION_CHECK = "voice.conversation_check"
    CALENDAR = "calendar.today"
    CORPUS_LIST = "corpus.list"
    CORPUS_STATUS = "corpus.status"
    CORPUS_CLARIFY = "corpus.clarify"
    DOCUMENT_ASK = "document.ask"
    CORPUS_FOLLOWUP = "document.selected_followup"


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def resolve_voice_action(text):
    plain = re.sub(r"^(?:(?:and|now|then|please|okay|ok|i meant) )+", "", normalize(text))
    plain = re.sub(r"^(?:can|could|would) you (?:please )?", "", plain)
    if re.fullmatch(
            r"(?:(?:do you )?hear (?:me|(?:the|this|my|that) (?:recording|audio|voice))(?: (?:now|clearly|okay))?"
            r"|(?:how|what) about (?:the|this|my|that) (?:recording|audio|mic|microphone)"
            r"|(?:is|does) (?:the|this|my) (?:mic|microphone|audio|recording) (?:on|working|work)"
            r"|are you (?:there|listening))(?: fonsi)?", plain):
        return VoiceAction.MIC_CHECK
    if re.fullmatch(r"is (?:this|that|it) (?:ok|okay|all right|alright)(?: now)?(?: fonsi)?", plain):
        return VoiceAction.CONVERSATION_CHECK
    if re.fullmatch(
            r"(?:what(?: s| is)|tell me|give me|say) (?:me )?(?:the )?(?:current |today s )?date(?: today| now)?"
            r"|what (?:date|day) (?:is it(?: today)?|is today|are we on)"
            r"|today s date|date today|today s day", plain):
        return VoiceAction.CALENDAR
    if re.fullmatch(
            r"(?:only )?(?:list|least|mist|show(?: me)?|what are) (?:all (?:of )?)?"
            r"(?:the |my |your )?(?:available )?(?:corpora|corpuses|corpura|corura)"
            r"(?: (?:that |do )?you (?:have(?: access to)?|can (?:access|search)))?"
            r"(?: (?:via|through|in) (?:your |the )?(?:rag(?: system)?|rack))?(?: right now)?", plain):
        return VoiceAction.CORPUS_LIST
    if re.fullmatch(
            r"(?:what|which) corpus (?:is (?:selected|active)|are you using)(?: right now)?"
            r"|which of (?:these|the) (?:three|3|corpora) is (?:your |the )?active corpus"
            r"|(?:(?:(?:what|which)(?: s| is)?|(?:give|tell|show) me) (?:your |the )?)?"
            r"(?:current|active|selected) (?:corpus|purpose)(?: right now| rate)?", plain):
        return VoiceAction.CORPUS_STATUS
    if (re.match(r"^(?:list|least|show|which|what(?: s| is))\b", plain)
            and re.search(r"\b(?:corpora|corpura|corura|corpuses)\b", plain)):
        return VoiceAction.CORPUS_CLARIFY
    if re.search(
            r"\b(?:cite|citations?|slides?|decks?|lectures?|notebooks?|course materials?|"
            r"(?:which|what) (?:page|row|slide) (?:was|is) (?:that|it)|"
            r"indexed documents?|(?:same|active|current|selected|this|those) (?:source|deck|corpus)|"
            r"(?:according to|based on|from|in|using|search|check) (?:[\w]+ ){0,6}"
            r"(?:documents?|reports?|files?|pdfs?|spreadsheets?|corpus))\b", plain):
        return VoiceAction.DOCUMENT_ASK
    if re.fullmatch(
            r"(?:who (?:is|wrote) (?:the author of )?|what is the title of )"
            r"(?:the |this )?(?:report|paper|document)"
            r"|how many pages (?:does (?:the|this) (?:report|paper|document) have|"
            r"(?:is|are) (?:in )?(?:the|this) (?:report|paper|document))"
            r"|(?:which|what) page is (?:the )?title on"
            r"|what is (?:section|chapter) (?:[0-9]+|one|two|three|four|five|six|seven|eight) about"
            r"|what conditions define the operational (?:mask|mass)(?: count)?(?: in the study)?"
            r"|what (?:period|time period|date range) does (?:the )?data cover"
            r"|what p value did the augmented (?:dickey|dickie) fuller test report"
            r"|what (?:error |performance )?metrics does (?:the )?best model achieve"
            r"|what (?:is|are) (?:an? |the )?(?:variational )?autoencoders?"
            r"|(?:what|which) (?:pages?|rows?|slides?|sources?) (?:did you find .+|was (?:that|it) on)",
            plain):
        return VoiceAction.CORPUS_FOLLOWUP
    return None
