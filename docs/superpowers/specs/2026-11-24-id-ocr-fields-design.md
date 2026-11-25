# ID reading: fewer fields (short design)

Size: small change. Status: approved by "execute my plan"; implemented 2026-11-24.

## Intent

Sign-up should read only the person's name and SR-code from the school ID, and collect less personal data. The owner wants the OCR to stop guessing at the rest of the card, and wants date of birth and "ID valid until" gone.

## What the owner decided

- OCR autofill reads exactly: last name, first name, middle initial, suffix, SR-code. (Follow-up: the field is "Middle initial", one letter.)
- Remove from the sign-up form, and everywhere else: date of birth, ID valid until.
- Email and mobile number are typed by the student (unchanged).

## What follows from that (my calls, for the owner to check)

1. **Program, college, year level and sex are no longer read by OCR.** The owner's list leaves them out. They stay on the form as typed fields, with the same required rules as today (program and year level required for students). In `registration_fields.py` they change from `ID` to `MANUAL`, which moves them to the second form section and stops autofill from touching them.
2. **Address is removed too** (owner's follow-up), the same way as date of birth: form, checks, admin, and a second migration drops the column.
3. **Existing stored date of birth and ID-valid-until values are deleted** by a migration that drops the two columns. Take a database backup first. The ID images are already deleted after sign-up, so there is no other copy.
4. **Ignore the card's header text** ("Batangas State University", "The National Engineering University", any web address) on every line before names are searched, matched ignoring case, spacing and a header split over two lines. A misspelled header is not caught (no fuzzy matching, to keep it small). Phrases stay in `ID_TEMPLATES` (`noise`) so more can be added.
5. **Keep the printed labels of fields OCR no longer reads** ("Program", "Address", "Date of Birth", "Valid until", "College", "Sex", "Year") in the template as noise filters, so those lines cannot be taken for a name.
6. **Add `python manage.py check_id_template <photo>`**: prints each line OCR read and what each field would get, so the template can be checked on a real card. Read-only.

## Goals

- OCR output is limited to name parts, suffix and SR-code.
- Date of birth and ID valid until exist nowhere: form, API, database, admin, tests, docs.
- Header text and removed-field lines never end up in the name.

## Non-goals

- No change to face matching, login, the borrowing rules or the admin's other pages.
- No new ID templates or position-based reading.
- Suffix handling is unchanged.

## Approach

One sensible way: shrink the field list, then remove what depends on the two deleted fields. The form, the autofill and the extract endpoint all read `registration_fields.py`, so most of the form change is in that one list. The other ways (hide the fields in the page only, or keep the columns unused) leave personal data stored, which the owner is trying to avoid.

## Where it touches

- `core/registration_fields.py`: remove date of birth, ID valid until and address; change source of program, college, year level, sex to manual.
- `core/registration.py`: remove date-of-birth and valid-until cleaning and checks.
- `core/idscan/mapping.py` and `core/registration_config.py`: OCR keeps names, suffix, SR-code only; header-text filter; labels kept as noise filters.
- `core/models.py` plus a new migration: drop `date_of_birth` and `id_valid_until`.
- `core/admin.py` and `templates/admin/user_detail.html`: remove the two fields (Django admin breaks if `admin.py` still lists a dropped column).
- New `core/management/commands/check_id_template.py`.
- Tests (`tests_idscan`, `tests_registration`, `tests_names`) and `docs/REGISTRATION_AND_FACE_LOGIN.md`.

## Left to the builder

Exact wording of the loose match for header text, and the check command's output layout.
