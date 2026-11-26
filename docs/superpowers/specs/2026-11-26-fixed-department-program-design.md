# Role-driven registration fields — design

**Size:** a small change.

## Intent

REUSE is only for CICS, and BSIT is the only program it covers. Sign-up should not ask for
either, and should only ask students for a year level.

## Decisions (owner)

- On "Your details", **User type comes first** and decides which fields appear.
- **Department:** everyone sees a read-only `CICS`. It is saved in the existing `college` column.
- **Program:** students see a read-only `BSIT`. Faculty and Staff don't see it and get it saved blank.
- **Year level:** shown to students and required of them. Hidden for Faculty and Staff and saved blank.
- The browser and the server check the same rules. The server saves the fixed values whatever
  the browser sends.
- The rest of sign-up stays as it is.

## Non-goals

- No change to existing accounts, the admin "Add user" or "Edit user" pages, `seed_demo`, or the
  ID-reading labels.
- No change to the review screen's password row. That is a separate, still-pending change.

## Approaches

1. **Two attributes on `Field` in `registration_fields.py` (chosen):** `fixed` (a read-only value
   the server saves) and `only_for` (the user types who see the field and get it saved). The form,
   the review screen and `clean_registration` all read the one field list, as they already do.
2. Hard-code the values in `clean_registration` and the template. Rejected: the browser and the
   server would each carry their own copy of the rules.
3. Model field defaults. Rejected: needs a migration, also changes admin-created accounts, and
   can't depend on user type.

## How it was built

- `FIELDS` gives User type, Department (`college`), Program and Year level first. `ROLE_FIELDS`
  draws them in a "Your role" group above "From your school ID".
- Fixed fields render as `readonly` inputs, styled like disabled controls.
- `register.js` hides `only_for` fields until the user type matches, and leaves them out of the review.
- `clean_registration` sets fixed values and blanks `only_for` fields for other user types,
  before validating.
