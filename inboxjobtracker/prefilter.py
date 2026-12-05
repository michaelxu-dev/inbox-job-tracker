"""Shared prefilter and fetch-window helper, used by every mail source.

Deliberately generous: a false positive costs one cheap classification, a false
negative loses a rejection forever. Source-agnostic so the Graph reader and the
Outlook COM reader cannot drift apart.
"""
import re
import sys

SUBJECT_HINTS = re.compile(
    r"\b(application|applying|applied|candidat\w+|interview|recruit\w*|talent|"
    r"hiring|position|vacancy|job|req(uisition)?|role at|your submission|"
    r"next steps?|assessment|screening|offer|"
    # The phrase BODY_HINTS already trusts, on the line that carries it more
    # often. Asana's rejection after an interview was subjected "Thank you
    # for your interest in Asana!" and dropped with no reason at all - see
    # BODY_HINTS below for the other half.
    r"thank you for your interest)\b",
    re.I,
)
BODY_HINTS = re.compile(
    r"(thank you for (your interest|applying)|your application|applied (for|to)|"
    r"the (position|role) of|we regret|unfortunately|move forward|not selected|"
    r"schedule (a|an) (call|interview)|hiring team|talent acquisition|"
    r"recruit(er|ing) team|"
    # A rejection after an interview, from a named recruiter at the employer's
    # own domain, that matched nothing here: "Senior Product Security Engineer
    # role at Asana ... we have concluded that another candidate's
    # qualifications more closely align". The plural alone was listed, so
    # "another candidate" was not; nor was "role at", which the subject
    # pattern has had all along. Measured on 1,740 real inbox messages: each
    # lets in this one mail and nothing else.
    r"other candidates?|\brole at\b|"
    # A coordinator confirming a booked interview, which the rest of this
    # pattern had no word for. "Asana Confirmation: (Michael Xu), Senior
    # Security Engineer" was dropped with no reason at all: the subject says
    # "confirmation" and not "interview", the sender is a named human at the
    # employer's own domain, and the body opens "Thank you for sharing your
    # availability" rather than "thank you for applying". Twelve other mails
    # in that thread were kept, so the loss was invisible - and the reply to
    # it survived on its own quoted text, which is how a thread ends up with
    # its root missing.
    #
    # These two rather than "confirm\w*" in the subject, which was measured
    # on 3000 real messages: the subject word costs twelve bank, government
    # and newsletter mails to catch this one, and these cost none.
    r"interviewers?\s*:|your availability)",
    re.I,
)
ADDRESS_HINTS = re.compile(r"(careers?|recruit\w*|talent|hr|jobs?|hiring|no-?reply)", re.I)
NAME_HINTS = re.compile(
    r"(careers?|recruit\w*|talent acquisition|hiring|human resources)", re.I
)

# Mail from these platforms is almost always application-related.
ATS_DOMAINS = (
    "myworkday.com", "workday.com", "greenhouse.io", "lever.co", "hire.lever.co",
    "icims.com", "taleo.net", "oraclecloud.com", "smartrecruiters.com",
    "ashbyhq.com", "successfactors.com", "sap.com", "jobvite.com", "workable.com",
    "breezy.hr", "bamboohr.com", "recruitee.com", "teamtailor.com", "avature.net",
    "brassring.com", "silkroad.com", "jazzhr.com", "applytojob.com", "eightfold.ai",
    "phenompeople.com", "hiringthing.com", "paylocity.com", "dayforcehcm.com",
    "linkedin.com", "indeed.com", "ziprecruiter.com", "glassdoor.com",
    # The vendors' *mail* domains, which are not their main ones and were in
    # the other ATS list but not this one. A Greenhouse acknowledgement from
    # us.greenhouse-mail.io was therefore not hiring correspondence at all,
    # and came out Unclear at high confidence - the gate's way of saying "this
    # is not about a job".
    "greenhouse-mail.io", "teamtailor-mail.com", "kula.ai", "modernloop.io",
    "njoyn.com", "shl.com", "ats.rippling.com",
)


def tracked_senders(store, own=()):
    """Addresses that have already sent mail the store files under a job.

    Everything else here guesses from words, and the words run out exactly
    where it matters: an employer's first message is a template full of
    "thank you for applying", and the ones after it are a recruiter writing
    in their own. Both Asana mails this lost - an interview confirmation in
    November and a rejection in December - came from the recruiter who had
    already sent twenty mails the store had filed, and a third of the
    phrasings they used were in no list. Measured on 1,740 real inbox
    messages, keeping mail from these senders admitted four that the words
    missed - the Asana rejection, an interview booked with Xero, a Karat
    reply and a Vancity invitation - and nothing else.

    The address, not the domain: an application to Amazon must not let in
    every order confirmation. Never a personal mailbox, a job board, an ATS
    or calendar sender (which name no employer), or the reader's own.
    """
    from .rules import is_job_board, is_personal_mail, names_no_employer
    own = {a.lower() for a in own}
    senders = set()
    for row in store.values():
        if row.get("status") in (None, "Unclear"):
            continue
        address = (row.get("from_address") or "").strip().lower().strip("<>")
        if "@" not in address or address in own:
            continue
        domain = address.rsplit("@", 1)[-1]
        if is_job_board(address) or is_personal_mail(address) \
                or names_no_employer(address, domain):
            continue
        senders.add(address)
    return senders


def is_candidate(subject, from_name, from_address, preview, tracked=()):
    """Return the list of reasons this message looks application-related ([] if not).

    `tracked` is `tracked_senders(store)`: mail from somebody already writing
    to the reader about an application is kept whatever it says."""
    subject = subject or ""
    from_name = from_name or ""
    from_address = (from_address or "").lower()
    preview = preview or ""

    domain = from_address.split("@")[-1] if "@" in from_address else ""
    reasons = []
    if domain and any(domain == d or domain.endswith("." + d) for d in ATS_DOMAINS):
        reasons.append("ats-domain")
    if SUBJECT_HINTS.search(subject):
        reasons.append("subject")
    if BODY_HINTS.search(preview):
        reasons.append("body-preview")
    if ADDRESS_HINTS.search(from_address):
        reasons.append("sender-address")
    if NAME_HINTS.search(from_name):
        reasons.append("sender-name")
    if from_address.strip("<> ") in tracked:
        reasons.append("tracked-sender")
    return reasons


def lookback_days(cfg, argv=None):
    """Days of mail to scan. `--days N` (or a bare N) overrides lookback_days in
    config.json for one run, so a quick "just the last week" check needs no edit
    to the config. The store is durable either way — a short window scans less,
    it does not discard what earlier runs already recorded."""
    argv = list(sys.argv[1:] if argv is None else argv)
    value = None
    for i, arg in enumerate(argv):
        if arg in ("--days", "-d") and i + 1 < len(argv):
            value = argv[i + 1]
        elif arg.startswith("--days="):
            value = arg.split("=", 1)[1]
        elif arg.isdigit():
            value = arg
    if value is None:
        return int(cfg["lookback_days"])
    try:
        days = int(value)
    except ValueError:
        sys.exit("--days needs a whole number of days, got %r" % value)
    if days < 1:
        sys.exit("--days must be at least 1, got %d" % days)
    return days
