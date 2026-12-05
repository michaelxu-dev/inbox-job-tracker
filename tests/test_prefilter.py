"""What the prefilter lets through, and what it must keep out.

Written when a real interview confirmation was found missing from a store of
499 messages. Nothing reported it: twelve other mails from the same employer
were kept, the thread looked complete, and the reply to the lost mail survived
on its own quoted text. It surfaced only because the interview it booked had
no time on screen.

The prefilter is the one gate with no second chance. Everything after it can
be corrected by hand; a message dropped here is never seen again, and is not
counted anywhere that would show it was dropped.

Mirrors Core/Tests/InboxJobTrackerCoreTests/PrefilterTests.swift.
"""
from inboxjobtracker.prefilter import is_candidate


ASANA_PREVIEW = (
    "Hi Michael,\r\n\r\n"
    "Thank you for sharing your availability! Please reply-all to this email "
    "with 'confirmed' if you received this confirmation:\r\n\r\n"
    "Date/Time: Nov 9, 2026 8:00pm-8:30pm UTC\r\n"
    "Interviewers: Heta Patel\r\n"
)


def test_a_coordinator_confirming_a_booked_interview():
    """The mail that prompted this, verbatim from the mailbox it was lost in."""
    assert is_candidate(
        "Asana Confirmation: (Michael Xu), Senior Security Engineer, Threat Response",
        "Heta Patel", "hetapatel@asana.com", ASANA_PREVIEW,
    ) == ["body-preview"]


def test_either_phrase_is_enough_on_its_own():
    """Either half would have saved it, so each is asserted separately."""
    for preview in ("Interviewers: Dana Lee",
                    "Interviewer: Dana Lee",
                    "Thanks for sending your availability."):
        assert is_candidate("Re: next week", "", "someone@example.com", preview)


def test_the_confirmations_that_are_not_about_a_job():
    """Measured on 3000 real messages: ``confirm\\w*`` in the subject would have
    caught the Asana mail and twelve of these with it. They are the reason the
    fix went in the body pattern instead, and they must stay out."""
    for subject in ("Basic BCeID Account Confirmation",
                    "Confirmation of Registration - Interac verification service",
                    "Confirm Your Name Before the Letter Goes Out",
                    "SpaceX IPO Confirmed: Claim Your Stake Today",
                    "Middle East Headlines, Fed Chair Confirmation Hearing",
                    "EI Confirmation"):
        assert "subject" not in is_candidate(subject, "", "noreply@example.com", "")


def test_stock_availability_is_not_an_interview():
    """"Availability" alone is a shop's word as often as a recruiter's. The
    pattern asks for *your* availability - somebody writing to a person about
    their time."""
    assert is_candidate("Back in stock", "", "news@shop.example",
                        "Check availability in your area before it sells out.") == []


def test_the_old_entrances_still_work():
    assert "subject" in is_candidate(
        "Your application to Contoso", "", "x@example.com", "")
    assert "ats-domain" in is_candidate(
        "Hello", "", "no-reply@greenhouse-mail.io", "")


# --- a rejection after an interview ----------------------------------------
#
# Asana, 2026-12-04, from the recruiter who had run the interviews. The
# subject said "Thank you for your interest in Asana!", and the preview
# "another candidate" and "role at" - none of which this listed. Dropped
# before the rules ever saw it.

ASANA_REJECTION_PREVIEW = (
    "Hi Michael, Thank you for taking the time to talk Monica me about the "
    "Senior Product Security Engineer role at Asana. While we are impressed "
    "with your background and experience, we have concluded that another "
    "candidate's qualifications more closely align "
)


def test_a_rejection_after_an_interview():
    reasons = is_candidate("Thank you for your interest in Asana!",
                           "Heta Patel", "hetapatel@asana.com",
                           ASANA_REJECTION_PREVIEW)
    assert "subject" in reasons and "body-preview" in reasons


def test_each_half_is_enough_on_its_own():
    assert is_candidate("Thank you for your interest in Asana!", "",
                        "someone@example.com", "")
    for preview in ("we have concluded that another candidate's qualifications",
                    "the Platform Engineer role at Contoso"):
        assert is_candidate("Hello", "", "someone@example.com", preview)


def test_role_at_is_a_word_not_a_suffix():
    """Without the boundary "payroll at" and "control at" would pass."""
    assert is_candidate("Hello", "", "someone@example.com",
                        "Your payroll at the end of the month") == []


# --- senders already writing about an application -------------------------
#
# The words run out where it matters: the first mail from an employer is a
# template, and the ones after it are a recruiter writing in their own. Both
# Asana mails this lost came from somebody the store had already filed twenty
# mails from. Measured on 1,740 real inbox messages, keeping their mail
# admitted four the words missed and nothing else.

from inboxjobtracker.prefilter import tracked_senders


def _row(status, address):
    return {"status": status, "from_address": address}


STORE = {
    "1": _row("Invite to interview", "HetaPatel@Asana.com"),
    "2": _row("Unclear", "no-reply@lyftmail.com"),
    "3": _row("Acknowledge", "alerts@monster.com"),
    "4": _row("Reject", "a.friend@icloud.com"),
    "5": _row("Invite to interview", "calendar-notification@google.com"),
    "6": _row("Acknowledge", "no-reply@greenhouse-mail.io"),
    "7": _row("Reject", "me@michaelxu.dev"),
}


def test_who_counts_as_tracked():
    assert tracked_senders(STORE, ["Me@MichaelXu.dev"]) == {"hetapatel@asana.com"}


def test_a_tracked_sender_is_kept_whatever_it_says():
    tracked = tracked_senders(STORE)
    assert is_candidate("Quick note", "Heta Patel", "hetapatel@asana.com",
                        "Hi Michael, just following up.", tracked) == ["tracked-sender"]


def test_the_rest_of_the_domain_is_not():
    """An application to Amazon must not let in every order confirmation."""
    tracked = tracked_senders(STORE)
    assert is_candidate("Your order shipped", "", "orders@asana.com", "", tracked) == []


def test_the_senders_it_refuses_stay_refused():
    tracked = tracked_senders(STORE, ["me@michaelxu.dev"])
    for address in ("no-reply@lyftmail.com", "a.friend@icloud.com",
                    "calendar-notification@google.com", "me@michaelxu.dev"):
        assert "tracked-sender" not in is_candidate("Hello", "", address, "", tracked)
