"""The EmailJS email backend, with the EmailJS API replaced by a fake. No real email is sent."""
import io
import json
import urllib.error
from email.message import Message
from unittest import mock

from django.core import mail
from django.test import SimpleTestCase, override_settings

from core.integrations import email_emailjs
from core.integrations.email_emailjs import EmailJSBackend, EmailJSError

KEYS = dict(
    EMAILJS_SERVICE_ID="service_test", EMAILJS_TEMPLATE_ID="template_test",
    EMAILJS_PUBLIC_KEY="public_test", EMAILJS_PRIVATE_KEY="private_test",
)


def ok_response():
    response = mock.MagicMock()
    response.__enter__.return_value.read.return_value = b"OK"
    return response


@override_settings(EMAIL_BACKEND="core.integrations.email_emailjs.EmailJSBackend", **KEYS)
class EmailJSBackendTests(SimpleTestCase):
    def setUp(self):
        sleep = mock.patch.object(email_emailjs.time, "sleep")  # keep the tests fast
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)
        email_emailjs._last_call = 0.0

    def sent_payloads(self, urlopen):
        return [json.loads(call.args[0].data) for call in urlopen.call_args_list]

    def test_send_mail_goes_to_emailjs_with_the_template_fields(self):
        with mock.patch.object(email_emailjs.urllib.request, "urlopen", return_value=ok_response()) as urlopen:
            count = mail.send_mail("Your REUSE sign-in code", "Your code is 123456.\nIt expires in 10 minutes.",
                                   "ignored@example.com", ["student@g.batstate-u.edu.ph"])
        self.assertEqual(count, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, email_emailjs.API_URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("User-agent"), email_emailjs.USER_AGENT)  # not Python's default
        self.assertEqual(self.sent_payloads(urlopen), [{
            "service_id": "service_test", "template_id": "template_test",
            "user_id": "public_test", "accessToken": "private_test",
            "template_params": {
                "to_email": "student@g.batstate-u.edu.ph", "subject": "Your REUSE sign-in code",
                "message": "Your code is 123456.\nIt expires in 10 minutes.",
            },
        }])

    def test_each_recipient_gets_its_own_call(self):
        with mock.patch.object(email_emailjs.urllib.request, "urlopen", return_value=ok_response()) as urlopen:
            mail.send_mail("Hi", "Body", None, ["a@g.batstate-u.edu.ph", "b@g.batstate-u.edu.ph"])
        self.assertEqual([p["template_params"]["to_email"] for p in self.sent_payloads(urlopen)],
                         ["a@g.batstate-u.edu.ph", "b@g.batstate-u.edu.ph"])

    def test_a_refusal_raises_with_the_reason(self):
        refusal = urllib.error.HTTPError(email_emailjs.API_URL, 403, "Forbidden", Message(),
                                         io.BytesIO(b"API calls are disabled for non-browser applications"))
        with mock.patch.object(email_emailjs.urllib.request, "urlopen", side_effect=refusal):
            with self.assertRaisesRegex(EmailJSError, "403.*non-browser"):
                mail.send_mail("Hi", "Body", None, ["a@g.batstate-u.edu.ph"])

    def test_no_connection_raises(self):
        with mock.patch.object(email_emailjs.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaisesRegex(EmailJSError, "could not be reached"):
                mail.send_mail("Hi", "Body", None, ["a@g.batstate-u.edu.ph"])

    def test_fail_silently_counts_only_what_was_sent(self):
        refusal = urllib.error.HTTPError(email_emailjs.API_URL, 400, "Bad Request", Message(), io.BytesIO(b"bad"))
        with mock.patch.object(email_emailjs.urllib.request, "urlopen", side_effect=[refusal, ok_response()]):
            messages = [mail.EmailMessage("One", "x", None, ["a@g.batstate-u.edu.ph"]),
                        mail.EmailMessage("Two", "y", None, ["b@g.batstate-u.edu.ph"])]
            self.assertEqual(EmailJSBackend(fail_silently=True).send_messages(messages), 1)

    def test_calls_are_spaced_to_one_per_second(self):
        with mock.patch.object(email_emailjs.urllib.request, "urlopen", return_value=ok_response()):
            mail.send_mail("One", "x", None, ["a@g.batstate-u.edu.ph"])
            self.sleep.assert_not_called()  # nothing sent just before
            mail.send_mail("Two", "y", None, ["b@g.batstate-u.edu.ph"])
        self.sleep.assert_called_once()
        self.assertGreater(self.sleep.call_args.args[0], 0)
