# Nivaran AI: user guide

Nivaran AI is a place to report local problems, such as a pothole, a broken streetlight, dirty water or uncollected
garbage. You describe the problem in your own words, in Marathi, Hindi or English. The system finds the right
department, and you can follow your complaint until it is fixed.

"Nivaran" means redressal: putting a problem right.

> This is a demonstration. No real department receives these complaints. **In an emergency, call 112.**

- [For citizens](#for-citizens)
- [For officers](#for-officers)

## For citizens

### Report a problem

1. Open the citizen app and choose **मराठी**, **हिंदी** or **English**. You do not need an account.
2. Describe the problem and the place, then press **Send**. If you see a **Speak** button, you can record up to 30
   seconds instead.
   > Example: "There is a big pothole near the bus stand in Loha. A scooter fell yesterday."
3. If something important is missing, the app asks a short question. Answer it in the same way.
4. Check the draft. You can correct the type of problem, the place and the urgency. If you change the description,
   press **Update the draft**.
5. Press **Confirm and submit**. **Nothing is sent before you press it.**
6. You get a number such as `NVR-000012`. Press **Track this complaint** to follow it.

The app may tell you that similar complaints were filed near you. You can still file yours, and it gets its own number.

### Follow your complaint

Open **My complaints** and choose the complaint.

| Status | What it means |
|---|---|
| Submitted | We have received it |
| With an officer | A person is checking it |
| Sent to the department | The department has the work order |
| Work in progress | The department has started |
| Please confirm the fix | The work is reported as done. Please answer |
| Reopened | You said it is not fixed, so it goes back to an officer |
| Closed | You confirmed that it is fixed |
| Not accepted | An officer could not accept it. The reason is shown |

Press **Why was it sent here?** for an explanation of the decision.

### When the work is reported as done

- **Yes, it is fixed** closes the complaint.
- **No, it is not fixed** lets you write what is still wrong. An officer then looks at it again.

Only you can close a complaint as fixed. The AI never can.

### Your privacy

- You can report without giving your name or phone number.
- Complaints about things like violence, harassment or a child in danger always go to a person. Your contact details are
  hidden from ordinary officers.
- Voice recordings are turned into text and not stored.
- Your browser remembers your complaints. On another phone, or after clearing the browser, **My complaints** is empty, so
  write down your number.

### Questions

**The AI understood something wrong.** Correct it in the draft before you confirm.

**There is no Speak button.** Voice is not switched on, or the browser does not allow the microphone. Please type.

**It says automatic help is off.** You can still file. An officer will read your complaint.

## For officers

Open the officer console and enter the officer token you were given.

### Your daily work: Review queue

The most urgent complaints are at the top. **AUTO** means the system already sent it to a department. **HUMAN** means it
is waiting for you. Select a ticket number to open it. You see a summary, the category and why it was chosen, the rules
that applied, similar past cases and everything that has happened so far.

Text marked "AI-generated" can be wrong. Read the original text when in doubt.

| Button | Use it to |
|---|---|
| Approve assignment | Send the complaint to the proposed department |
| Change department | Choose another department. You approve it afterwards |
| Propose resolution | Tell the citizen it is solved. The citizen then confirms or disputes |
| Escalate | Alert the department that this is taking too long |
| Reject | Refuse the complaint. The citizen sees your reason |
| Set priority | Correct the priority |
| Add note | Leave a note for other officers |

In the demonstration, **Demo: department completes work** plays the part of the department.

### Main rules

| Label | Why the complaint is waiting for you |
|---|---|
| R0 | No category fits |
| R1, R2, R3 | Sensitive category: only a person may handle it |
| R4 | The AI was not sure enough |
| R5 | Someone may be in danger. **Look at these first** |
| R6 | The citizen says the problem is not fixed |
| R7 | The AI was not available |
| R8 | The text tried to give the system orders |

### Other pages

| Page | What it shows |
|---|---|
| Incidents | Complaints about the same problem. Each keeps its own number. Open a ticket to confirm or undo the grouping |
| SLA board | Complaints close to or past their deadline, and places where problems repeat |
| Traces | A public record of how the AI handled each complaint |
| Audit log | Who did what, and when |
| Red team | Test whether a trick message can fool the system. No ticket is created |
| Category policy | The official categories, deadlines and which are sensitive |

Contact details of protected citizens can be opened only with the separate reviewer token, and every use is recorded.
