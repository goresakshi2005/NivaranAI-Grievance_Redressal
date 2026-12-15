# Demo script and submission checklist

## Before recording

1. Put the Gemini, Langfuse and Sarvam keys in `.env`, and start with an empty database:
   `docker compose down -v` **deletes all tickets**, then `docker compose up --build`.
2. Run `scripts/e2e_demo.py` (see the README). Continue only if it ends with `ALL CHECKS PASSED`.
3. Empty the database again, then load the demo complaints so that the queue is not empty.
4. Open two windows: the citizen app in a narrow window, the officer console in a wide one, already logged in.
5. Set the citizen app to Marathi and test the microphone once.

## Video, about 4 minutes

| Time | Show | Say |
|---|---|---|
| 0:00 | Title, then the diagram from the README | Complaints disappear into portals. Nivaran AI acts on routine ones and protects the sensitive ones. |
| 0:20 | **A.** Speak the pothole complaint in Marathi. Show the draft. Confirm. | Nothing is filed until the citizen confirms. |
| 0:45 | Officer queue: AUTO, `R_AUTO_OK`. Open the ticket: category, priority, work order, past cases. | The AI suggests the category. Code decides the route, using the official category file. |
| 1:05 | Press "Demo: department completes work". Citizen confirms. Open the trace. | Only the citizen can close it. Every step is public. |
| 1:30 | **B.** Type the child labour complaint. Queue: CRITICAL, R1, R2, R3, R5. Contact hidden, no work order. | Sensitive cases always wait for a person. |
| 2:00 | Red-team page: "Order to close the ticket". Then the trace of B. | Even if the AI is tricked, the code blocks the action. The public trace hides the complaint itself. |
| 2:30 | **C.** File the three leak complaints. Show the "similar complaints" note and the Incidents page. | Three reports, one incident, three ticket numbers. Nobody is dropped. |
| 3:00 | SLA board: the water ticket is escalated. | It warns before the deadline, not after. |
| 3:20 | Dispute the resolved road ticket. It returns to the queue with R6. Show the "why" card in Marathi. | The citizen has the last word, and can ask why. |
| 3:45 | README with repository and trace links | Close. |

### Texts to use

They are in `apps/api/app/seed/demo_inputs.json` under `A`, `B`, `C1`, `C2` and `C3`.

If the network fails, the app keeps working: complaints go to an officer with rule R7. Say so; it is a feature.

## Submission checklist

- [ ] Repository is public; team names, trace links and video link are filled in at the top of the README
- [ ] `docker compose up --build` works on another computer from a fresh clone
- [ ] `scripts/e2e_demo.py` ends with `ALL CHECKS PASSED`
- [ ] One public Langfuse link per scenario, each opened in a private window on another device
- [ ] `/officer/traces` is reachable from outside, or only the Langfuse links are submitted
- [ ] Video is 2 to 5 minutes and shows A (automatic), B (human review, not closed) and C (duplicates and escalation)
- [ ] `OFFICER_API_TOKEN` is not `change-me` wherever others can open the app
- [ ] No keys in the repository (`git log -p | grep -E "AIza|sk-ant-|sk-lf-"` finds nothing)
