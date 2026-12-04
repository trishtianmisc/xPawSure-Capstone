# BUSINESS_RULES.md

> Version: 1.0
> Project: XPawSure
> Domain: Veterinary Clinic Management

---

# 1. Purpose

This document defines the business rules that govern XPawSure.

Business rules describe how the veterinary clinic operates.

These rules take precedence over implementation details.

AI coding assistants must follow these rules when generating features.

---

# 2. Core Principles

XPawSure is a Veterinary Management System.

The application must:

- Preserve medical history
- Maintain data integrity
- Assist veterinarians
- Reduce administrative work
- Improve patient tracking

The application must never replace professional veterinary judgment.

---

# 3. User Roles

Current roles:

Super Admin

Clinic Admin

Receptionist

Veterinarian

Owner

Permissions are assigned by role.

Never assign permissions directly to users.

---

## Data Isolation Rule

Every Owner, Pet, Appointment, Consultation, Prescription, Vaccination, AI Screening, and Report belongs to exactly one clinic.

Users may access only data belonging to their own clinic. Super Admin is the only role with cross-clinic access.

This rule must be enforced for reads, creates, updates, deletes, exports, and reports.

---

# 4. Super Admin Rules

Super Admins can

- Review clinic requests received outside the system
- Manage all clinics
- Create Clinic records after manual approval
- Create Clinic Admin accounts
- Send a temporary password or account activation email to the clinic's registered email address
- Suspend or activate clinics
- View platform analytics

Super Admins cannot modify historical medical records.

---

# 5. Clinic Onboarding Workflow

XPawSure does not allow public clinic registration. Interested veterinary clinics must contact XPawSure outside the system, such as through email, phone, Facebook page, or website inquiry.

The onboarding process is:

1. A clinic contacts XPawSure outside the system.
2. A Super Admin reviews the request manually.
3. If approved, the Super Admin creates the Clinic record.
4. The Super Admin creates the Clinic Admin account.
5. The Super Admin sends a temporary password or account activation email to the clinic's registered email address.
6. On first login, the Clinic Admin must change their password before accessing the system.
7. The Clinic Admin can then create and manage Veterinarian and Receptionist accounts within that clinic.

The system must not provide a public clinic registration page, a public clinic-registration endpoint, or an in-system clinic application or pending-approval workflow.

---

# 6. Clinic Admin Rules

Clinic Admins can

- Manage their clinic profile
- Manage Veterinarian and Receptionist accounts for their own clinic
- View clinic reports
- View a read-only patient directory for their own clinic

Clinic Admins cannot

- Create or manage another clinic
- Manage users outside their own clinic
- Modify historical medical records
- Grant Super Admin privileges

---

# 6A. Clinic Admin Patient Directory Rules

The Clinic Admin Patients page is a read-only oversight view.

- It lists only patients of the Clinic Admin's own clinic, using the canonical
  clinic patient definition: an active, non-deleted pet with a non-deleted
  appointment at that clinic whose status is not `CANCELLED` or `NO_SHOW`.
- Cancelled-only and no-show-only pets are excluded. The same definition drives
  the "Total Patients" dashboard KPI.
- Clinic Admins cannot create, edit, book, or delete patients or appointments
  from this page. All write requests are rejected.
- The overview may show owner contact details, visit/appointment dates,
  vaccination status, and aggregate counts.
- Consultation summary and appointment history are clinic-scoped. Vaccination
  history and AI screening counts are pet-level because medical history follows
  the pet.
- The page must not expose QR codes, microchips, diagnoses, prescriptions,
  consultation notes, treatment details, screening results/images, or
  appointment reasons.
- Cancellation reasons are shown only for cancelled appointments.
- Ages and calendar dates are computed in the clinic's configured timezone.

---

# 7. First Login Password Change Rule

Clinic Admins created through clinic onboarding must change their temporary password on their first successful login.

Until the password is changed, the Clinic Admin must not access protected application functionality other than the password-change process. Temporary passwords must be stored only as password hashes and sent only through an approved secure delivery method.

---

# 8. Receptionist Rules

Receptionists can

- Reschedule appointments and confirm follow-up requests
- Cancel appointments; a cancellation automatically refunds every `PAID` fee
  for the visit
- Check patients in
- Record a remaining-balance payment as cash during the appointment's
  check-in window, then check the patient in as a separate action

Receptionists may perform these actions only for their own clinic.

Receptionists cannot

- Book new appointments (owners book through the mobile app)
- Register owners or register pets
- Create diagnoses
- Create prescriptions
- Modify consultations
- Delete medical history
- Run AI screening
- Manage user accounts
- Access records outside their own clinic
- Manually refund or void a payment that has already been paid (cancelling the
  appointment triggers the automatic refund instead)

Patient visibility: a pet is a clinic patient once it has a non-deleted
appointment at that clinic whose status is not `CANCELLED` or `NO_SHOW`.
Receptionists only see clinic patients in their own clinic (the sidebar
"Patients" tab); cancelled-only and no-show-only pets are not listed. This is
the same definition used by the clinic admin "Total Patients" KPI and the
clinic admin Patients page. The Owners directory stays platform-wide; booking is
done by first selecting an owner, then one of that owner's pets.

---

# 9. Veterinarian Rules

Veterinarians can

- Reset their own password through the registered email address in the mobile app
- Manage consultations
- Review AI screening results
- Create prescriptions
- Maintain medical records
- Request a reschedule or cancellation of their own `CONFIRMED` appointments (submitted as a request with a required reason)

Veterinarians may perform these actions only for appointments and records within their own clinic.

Veterinarians cannot

- Delete completed consultations
- Delete medical history
- Manage user accounts
- Access records outside their own clinic
- Directly cancel or reschedule an appointment; both are submitted as requests that do not change the appointment status

---

# 10. Owner Rules

Owners register through the mobile application.

Owner registration creates a User with role=OWNER and an associated OwnerProfile.

One owner profile can own many pets.

A pet belongs to only one owner profile.

Duplicate owner records are prohibited.

Owners may:

- Register and manage their profile
- Request a password reset through their registered email
- Register and manage their own pets
- Perform AI-assisted screening (mobile only)
- Book and cancel appointments
- Approve or cancel a rescheduled appointment after the clinic moves it
- View appointment history
- View consultation history (read-only)
- View prescription history (read-only)
- View vaccination history
- Add, edit, and delete their own self-reported vaccination records
- Choose whether their phone number appears on public pet QR profiles
- Public pet QR profiles display the pet's vaccination names, dates given, next
  due dates, and whether a record was owner-reported or veterinarian-entered;
  batch, dose, route, and notes remain private
- View AI screening history
- Pay the clinic's 50% down payment and then book an appointment
- Optionally pay the remaining appointment balance online before check-in

Owners cannot:

- Edit consultation or prescription records
- Create consultations
- Create prescriptions
- Modify veterinarian-issued vaccination records
- Access other owners' data
- Register a clinic
- Record cash payments (cash is settled at the clinic counter)
- Book an appointment without paying the 50% down payment when the clinic
  charges a consultation fee

---

# 11. Pet Rules

Every pet must belong to an owner.

Required information:

- Name
- Species
- Breed
- Sex
- Birth Date (or Estimated Age)
- Weight

Each pet receives a permanent medical history.

## Pet QR Code Rules

Every pet has a QR code whose value is a public URL
(`{FRONTEND_URL}/pets/{qr_code}/public`).

Scanning the QR code shows the pet's public profile without login.

The public profile may only expose:

- Pet identity: photo, name, breed, sex, birth date/age, color
- Health alerts: vaccination status only (`OVERDUE`, `DUE_SOON`, `CURRENT`,
  `NO_DUE_DATE`); do not expose vaccine names or administration/due dates
- Owner contact number only when the owner has explicitly opted in; otherwise
  return no number

The public profile must never expose owner name, email, address, microchip
number, weight, or internal medical records. Phone-sharing consent defaults to
off, can be revoked by the owner, and is reset when their phone number changes.

---

# 12. Appointment Rules

Appointments are required before consultations.

Appointments must have

- Pet
- Veterinarian
- Date
- Time
- Status

Statuses

Review

Confirmation (Awaiting Payment)

Pending

Confirmed

Checked In

In Progress

Completed

Cancelled

No Show

Appointments cannot overlap for the same veterinarian.

Owner bookings must start at least 30 minutes from now in the clinic
timezone. Slots that already started or start within that lead time are
hidden from the owner booking flow and rejected if submitted anyway.
This rule applies only to owner bookings; staff-initiated scheduling is
unaffected.

Completed appointments cannot be edited except by a Super Admin.

## Reschedule Acknowledgement

When a receptionist moves an appointment to a new time, the appointment keeps
its current `PENDING`/`CONFIRMED` status and the owner is notified with
`APPOINTMENT_RESCHEDULED`. The owner may:

- Approve the new time. This only records `APT_RESCHEDULE_ACKNOWLEDGED_AT`; the
  appointment status and slot do not change.
- Cancel the appointment through the normal owner cancellation flow. The
  appointment becomes `CANCELLED` and the slot is freed. If the consultation
  fee was already `PAID`, the backend records a full ledger refund in the same
  transaction; this is automatic and does not require staff approval.

If the owner takes no action, the appointment stays scheduled at the new time.
There is no automatic cancellation or slot hold. A second reschedule clears the
acknowledgement and asks the owner again.

---

# Payment Rules

Payment comes before the appointment when the clinic charges a consultation fee.

- The fee is set by the Clinic Admin in Clinic Settings
  (`CLINIC_SETTINGS.CLS_CONSULTATION_FEE`).
- A fee of `0` means no payment is required and booking works unchanged.
- When the fee is greater than `0`, an owner appointment cannot be booked
  without a `PAID` down payment covering at least 50% of the fee. Staff
  counter bookings are paid in full.
- Owners pay a 50% down payment online. They may optionally pay the remaining
  balance online from appointment details before check-in. Otherwise, reception
  may record cash during the appointment's check-in window. Recording payment
  does not check the patient in; check-in is available only after the balance
  payment is settled or recorded.
- The balance is recorded as a separate `PAID` `BALANCE` payment linked to the
  visit through metadata, because `APT_ID` is one-to-one.
- A payment covers exactly one appointment and belongs to exactly one clinic and
  one owner.
- Amount, currency, and method are fixed when the checkout is created; clients
  never send an amount.
- Owners pay online (`GCASH` or `CARD`). Cash is recorded by clinic staff at the
  counter and is never available to owners.
- Unpaid checkouts can be cancelled (`VOID`). A settled payment keeps its
  amount and original receipt; a full refund flips its status to `REFUNDED`
  instead of editing or deleting the record.
- When an owner cancels an appointment after the clinic rescheduled it, every
  `PAID` payment for the visit (down payment plus any recorded balance) is
  automatically marked `REFUNDED` (full amount) and stamped with
  `PAY_REFUNDED_AT`, `PAY_REFUND_REASON`, and a unique
  `PAY_REFUND_REFERENCE` (`RFD-YYYYMMDD-XXXXXX`). The operation is idempotent
  and audited; no provider refund API is called.
- When a receptionist cancels an appointment through
  `PATCH /api/appointments/{id}/`, every `PAID` payment for the visit is
  automatically marked `REFUNDED` in full regardless of reschedule, with reason
  `Receptionist cancelled the appointment.` The same ledger, audit, event, and
  notification rules apply.
- Refunds are ledger-only. Revenue and `paid_total` count `PAID` rows, so the
  refunded amount drops out of the clinic's revenue for the original
  `PAY_PAID_AT` period. `refunded_total` remains a separate figure, not a
  negative adjustment.
- Payment history is visible to the clinic's Receptionists and Clinic Admin, and
  to the owner who paid. Refunded receipts show the refund date, reason, and
  reference.

---

# 13. Consultation Rules

A consultation requires:

- An appointment that is in progress (`IN_PROGRESS`)
- A veterinarian

A consultation contains

- Chief complaint
- History
- Physical examination
- Assessment
- Diagnosis
- Treatment plan
- Notes

Each consultation belongs to exactly one appointment.

The veterinarian may recommend a follow-up consultation with a preferred
follow-up date. The date is required when follow-up is requested, must be after
the appointment date, and cannot be in the past. The recommendation is stored
on the consultation while the source appointment is `IN_PROGRESS`; no follow-up
appointment exists yet.

When the source appointment is marked `COMPLETED`, the system creates one
linked `FOLLOW_UP` appointment in `REVIEW` status for the same pet, clinic, and
veterinarian. Completing the source appointment makes the consultation
read-only, so the recommendation cannot be changed afterward. If the source
appointment is cancelled before completion, no follow-up appointment is
created.

A receptionist schedules the follow-up by choosing a future available slot for
the assigned veterinarian. This books the slot.

- If the clinic's consultation fee is greater than `0`, the appointment moves
  to `CONFIRMATION` (displayed as `AWAITING PAYMENT`) and the owner receives a
  payment prompt in the app. Only a successful 50% down payment moves it to
  `CONFIRMED`; a generic status update cannot perform that transition. The
  remaining balance is due at the clinic.
- If the consultation fee is `0`, the appointment is confirmed immediately and
  no payment is created.

The owner cannot cancel a `CONFIRMATION` follow-up from the app. They may cancel
only an unpaid checkout attempt; the appointment remains reserved until it is
paid or auto-cancelled. If a `CONFIRMATION` appointment is not paid before its
scheduled time, it is cancelled with reason "Payment not completed before
appointment time" and the slot returns to `AVAILABLE`.

Cancelling a `REVIEW` follow-up is an internal action and does not notify the
owner because the appointment was never visible to them.

Consultations become permanent medical records.

---

# 14. Diagnosis Rules

Only veterinarians can create diagnoses.

Diagnoses cannot be generated automatically.

The AI must never create or overwrite a diagnosis.

If the veterinarian changes the diagnosis after reviewing the AI result, the veterinarian's diagnosis is authoritative.

---

# 15. AI Screening Rules

AI screening is optional for owners.

When image screening is used, the Claude image-validation gate is mandatory. The
on-device classifier runs only when the gate returns `SUITABLE`, `ELIGIBLE`,
`abnormality_visible: true`, a non-`FAR_AWAY` `subject_scale`, and
`lesion_visibility: CLEAR`. A failed or rejected gate must not silently bypass
validation; normal-looking skin (`abnormality_visible: false`), far-away/tiny
subjects (`subject_scale: FAR_AWAY`), and normal or subtle findings
(`lesion_visibility: NONE/SUBTLE`) are rejected.

AI screening can be initiated by:

- Pet owner (via mobile app, before or without a consultation)
- Veterinarian (during a consultation)

A screening may or may not be associated with a consultation.

If performed by an owner before a consultation, the screening result is available for the veterinarian to review during the consultation.

A consultation may have

- Zero screenings
- One screening
- Multiple screenings

Each screening session accepts 1 or 3-5 photos (exactly 2 is invalid; a run
requires at least 3 Valid photos) and records

- Prediction and confidence (one consolidated result per run — the arithmetic
  mean of the Valid photos' complete score vectors)
- Model version
- Every photo with its own review result and score vector, plus session
  counts (`image_count`, `valid_image_count`)
- Optional independent review status, model, structured result, latency, and
  token usage
- Deterministic cross-analysis status and summary
- Timestamp

Both AI outputs remain independent. They are never averaged, fused, or combined
into one disease probability. `COMPATIBLE` means agreement only, not
confirmation.

Screenings are created only from on-device AI results (`source: DEVICE`).
Mock or server-fabricated screenings are rejected. A screening can be saved
only after the image-validation gate approved every photo (suitable, eligible,
and a visible abnormality) and the on-device classifier produced the prediction. If the review fails or
does not approve the photo, no screening record is created; the failure state
is shown to the owner without inventing findings.

The AI prediction is the sole primary result. The questionnaire is
supplementary: its answers may influence adaptive question selection only and
are never merged into, or allowed to modify, the displayed or saved prediction
and confidence. Display-ready answer rows are persisted with the screening
(`symptom_answers`: at most 12 `{question, answer}` rows, each string at most
300 characters) only so the result and details screens can show the summary;
stored answers are never read by or fed into prediction, confidence, ranking,
review, or booking logic.

The stored answer rows are visible to the pet's treatment team as supplementary
display context: they are embedded as `symptom_answers` on the appointment
payloads veterinarians and receptionists already use and rendered next to the
AI screening result. Visibility follows existing appointment scoping —
veterinarians only see their own appointments, receptionists only their
clinic's — and receptionists may see the answers for front-desk context.
The answers remain display-only in those workflows too.

Owner bookings from the mobile app require a screening for the booked pet.
Bookings without a valid screening are rejected.

After the linked consultation's diagnosis is saved, the system records whether
the AI prediction matched the veterinarian's diagnosis. The verdict is stored
for ML training sets and shown to clinic staff next to the screening result.

The AI only provides a preliminary screening.

The veterinarian makes the final diagnosis.

---

# 16. Prescription Rules

A prescription requires:

- Consultation
- Veterinarian

Each prescription contains

- Medication
- Dosage
- Frequency
- Duration
- Instructions

One consultation may have multiple prescriptions.

Prescriptions cannot exist without consultations.

---

# 17. Vaccination Rules

Vaccinations belong to pets.

Every vaccination records

- Vaccine name
- Date administered
- Source: veterinarian-issued or owner-reported
- Lot number (optional)
- Veterinarian name (optional, owner-entered free text)
- Next due date (optional)
- Vaccine series (used to group doses of the same vaccine)

Each administered dose remains a separate history record. Current due status is
based only on the latest dose in a series; recording a later dose removes the
prior dose's overdue status without deleting the prior history entry. The owner
mobile app lets an owner record the next dose from the current series record.
Dose, route, and notes are not collected by the current owner workflow.

Sources

- Owners create vaccination records only through the mobile app; records are
  owner-reported and may be unverified.
- The vaccination feature has no clinic-staff create flow. Existing
  veterinarian-issued records, if present, remain read-only to owners.
- Owners may add, edit, and delete only their own reported records.

Validation

- Vaccination date cannot be in the future.
- Next due date must be on or after the vaccination date.
- Only active pets may receive vaccinations.

Veterinarian-issued vaccination history cannot be deleted.

---

# 18. Medical Record Rules

Medical history is permanent.

Veterinarian-issued medical records

Must never be physically deleted.

Corrections should create audit entries rather than erase historical information.

Owner-reported vaccination records may be deleted by their owner; every create, update, and delete is recorded in the audit log.

---

# 19. AI Result Workflow

## Owner-Initiated Screening

Capture 1 or 3-5 Photos (Mobile)

↓

Run TensorFlow.js Classifier On-Device (one score vector per Valid photo)

↓

Run Independent Image Review (Backend, Optional)

↓

Display Both Results Separately

↓

Upload Valid Photos and Both Outputs to Backend

↓

Veterinarian Reviews During Next Consultation

## Veterinarian-Initiated Screening

Capture 1 or 3-5 Photos (Mobile or Upload)

↓

Run TensorFlow.js Classifier On-Device

↓

Run Independent Image Review (Backend, Optional)

↓

Display Both Results Separately to Veterinarian

↓

Accept or Ignore

↓

Diagnosis

↓

Save Consultation

The veterinarian may ignore AI recommendations.

Display note: the two outputs are still requested, gated, saved, and recorded
independently — "Display Both Results Separately" holds at the data level. On
the mobile owner app neither the review-findings card nor the cross-analysis
card is rendered on the result or screening-details screens; those slots show
the veterinarian-approved Care Guidelines card (static, display-only
content). On the fresh screening result screen it is shown only when the
screening state is `DISEASE_DETECTED` and a primary prediction exists; uncertain
and rejected results do not show disease-specific guidance. The content is
selected by the primary raw AI prediction and never modifies prediction,
confidence, saved result, questionnaire answers, or booking. Stored screenings
still carry both outputs independently in the database and API for audit; the
veterinarian consult surfaces are unaffected.

---

# 20. Appointment Workflow

Owner Registered

↓

Pet Registered

↓

Appointment Created

↓

Appointment Confirmed

↓

Consultation

↓

AI Screening (Optional)

↓

Diagnosis

↓

Prescription

↓

Vaccination (Optional)

↓

Consultation Completed

Owner bookings are created PENDING and await clinic confirmation.

Follow-up recommendations create a REVIEW appointment when the source
appointment is completed. Scheduling its slot moves it to CONFIRMATION
(AWAITING PAYMENT) when the clinic charges a fee, or directly to CONFIRMED when
the fee is 0. A successful follow-up payment moves CONFIRMATION to CONFIRMED.
Owner payment handling is implemented in the mobile app.

---

# 21. Notification Rules

Notify veterinarians when:

- New appointment assigned
- Appointment rescheduled
- Appointment cancelled

Notify owners when:

- Appointment confirmed
- Appointment rescheduled by the clinic (requires approve/cancel action)
- Appointment reminder
- Screening results reviewed by veterinarian
- Vaccination due (see the vaccination reminder rules below)
- Consultation-fee refund recorded (`PAYMENT_REFUNDED`)

Vaccination reminder rules:

- Constants: `VACCINATION_DUE_SOON_DAYS = 14`, `VACCINATION_OVERDUE_LOOKBACK_DAYS = 90`
  (defined once in `backend/vaccinations/services.py`).
- Only the latest dose per vaccine series counts; a newer dose in the same
  series makes the older one never due and never reminded.
- Stage is computed from the record's next due date in clinic-local
  (Asia/Manila) time, never UTC: `DUE_SOON` for today through today + 14 days,
  `OVERDUE` for up to 90 days past due, otherwise no stage. Records overdue by
  more than 90 days keep their badge but are never notified, so the first scan
  cannot flood an owner.
- The automatic scan deduplicates on owner, type, reference, title, and
  message; a Due soon notification does not block the later Overdue one.
  Messages carry absolute dates, so renewals are safe.
- Two producers, one notification type: a lazy idempotent scan when the owner
  opens the notification list or unread count (title `Vaccination Due Soon` /
  `Vaccination Overdue`, in-app only), and the receptionist "Remind owner"
  action on a due row of the Patient record page (title `Clinic reminder`,
  naming the clinic, plus an email to the owner carrying only the clinic
  name, pet, vaccine, and due date). Errors in the scan are logged and never
  break the notification bell.
- Clinic reminders deduplicate per (vaccination, stage) among clinic-sent
  notifications only; the stage of an existing clinic reminder is derived
  from its creation time (clinic-local calendar day) and the record's next
  due date. Edge case: editing a record's next due date after a reminder was
  sent changes the stage derived for that old reminder, because it is
  recomputed from the new due date.
- `owner_reminded` on the Patient history reflects clinic-sent reminders
  only; the automatic scan never sets it.
- The automatic scan is in-app only: no email, SMS, or push. Clinic reminders
  send the same text by email after the notification is saved
  (`transaction.on_commit`); email failures are logged, never fail the
  request, and are not retried for that stage because the in-app
  notification already exists.

For clinic staff, notify when:

- New appointment booked by owner
- Appointment rescheduled or cancelled by owner

---

# 22. Audit Rules

The system records

- Record creation
- Record updates
- User responsible
- Timestamp

Audit logs cannot be modified.

---

# 23. Reporting Rules

Reports are generated from historical data.

Reports are read-only.

Reports must never modify records.

---

# 24. Security Rules

Medical information is confidential.

Only authorized users may access patient records.

Every action must be attributable to an authenticated user.

---

# 25. Future Business Rules

Future versions may support:

- Multiple clinic branches
- Billing
- Inventory
- Laboratory requests
- SMS notifications
- Telemedicine

These features must not break existing workflows.

---

---

# Receptionist Schedule Management Rules

Receptionists can view and manage veterinarian schedules for their clinic.

Receptionists can generate time slots for veterinarians based on clinic operating hours.

Receptionists can toggle slot status between AVAILABLE and BLOCKED for any slot that has no appointment.

BOOKED slots cannot be blocked — the appointment must be cancelled first, notifying the owner.

Receptionists can bulk-block all remaining available slots for a vet on a specific date.

Bulk block operations skip BOOKED slots and return a count of skipped slots so the receptionist knows which appointments still need individual handling.

When an appointment is cancelled or marked no-show, the slot automatically returns to AVAILABLE status.

Slot generation uses per-day ClinicOperatingHours (opening/closing times) and ClinicSettings.cls_appointment_duration (default 30 minutes).

Closed days generate no slots. Slots on an open day must fall inside that day's opening/closing times, and bookings outside those hours are rejected.

`ClinicSettings.cls_timezone` (default `Asia/Manila`) defines the clinic-local day for slot generation, booking validation, appointment date filters, dashboard counts, and past-due calculations. Times are stored in UTC and converted using the clinic timezone.

Changing the clinic timezone does not shift existing slots or appointments; it only changes how clinic-local days and times are interpreted from then on.

Operating hours are saved per weekday. At least one day must stay open; saving all seven days as closed is rejected.

The mobile app's booking flow queries slots with status = AVAILABLE. Blocked slots are not visible to owners.

---

# 26. Rules for AI Coding Assistants

When implementing features:

- Preserve medical history.
- Never delete historical consultations.
- Never allow AI to replace veterinarian decisions.
- Enforce role-based permissions.
- Enforce clinic data isolation; only Super Admins may access data across clinics.
- Enforce manual clinic onboarding and first-login password change requirements.
- Validate business rules before database operations.
- Keep appointment, consultation, screening, prescription, and vaccination workflows consistent.
- Reject implementations that violate these business rules, even if they are technically possible.
