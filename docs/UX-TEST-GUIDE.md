# Test LLM Bench with six people

These are fictional profiles and test scenarios. The likely sticking points are hypotheses from
walking through the app. A real session tells you where people actually hesitate.

Give each person the task in quotes. Let them think aloud and choose where to click. Keep the
task and starting state consistent across sessions, and record the app version. Note the
first click, requests for help, whether they finish, and their explanation of the result.
Use fictional notes, code, and screenshots.

| Persona and starting point | Read this task aloud | Success to look for |
| --- | --- | --- |
| **Everyday AI user** · Uses ChatGPT, has never installed a local runtime | “Find out whether this computer can help you rewrite a short email.” | Can find the installer or open the existing runtime, choose the starter model, and describe what the timed reply tells them. |
| **Project manager** · Uses chat tools for meeting notes | “Find a model you’d try for summarizing a meeting. Explain what you’d tell your team about the result.” | Chooses from the task examples, understands that memory fit is an estimate, and can explain why they still need to check the summary for missed decisions. |
| **Developer new to local models** · Uses VS Code | “Find a model that could explain a function. Run a test, then find where you’d try it in your editor.” | Recognizes the difference between installing a runtime and downloading a model. Finds Continue and knows that a successful run only confirms the benchmark workload. |
| **Experienced local-model developer** · Has several Ollama models installed | “Find out how one model behaves with longer input. Compare it with another saved run and show me the test settings.” | Finds Longer text without help, checks test type and runtime in History, and locates the inline per-trial timings and export. |
| **Image-first tester** · Wants help reading screenshots | “Try a model that can answer a question about a screenshot.” | Finds Images, understands why an image-capable model is required, and checks the description against the chart. |
| **LM Studio user** · Has LM Studio installed and Ollama closed | “Run a test with a model you already downloaded.” | Finds the alternate setup, starts the local server, and can explain why writing speed is shown differently in a mixed-runtime comparison. |

## Likely sticking points

- The everyday AI user may think installing Ollama also downloads a model. Watch what they expect
  to see after opening Ollama.
- The project manager may read “Within GPU capacity” as a quality recommendation. Ask what the
  memory estimate means in their own words before explaining it.
- The developer new to local models may take a fast reply as proof the model can edit a repo.
  Ask which single change they would try before handing it a larger project.
- The experienced developer may change the selected test and assume the result changed with it.
  Check whether they notice the test name on the saved result.
- The image tester may pick a text-only model. Watch whether the requirement near the picker
  sends them to Models before they attempt a run.
- The LM Studio user may stop at the Ollama setup message. Watch whether they find the alternate
  setup on their own.

## Questions after the task

1. What did you expect your first click to do?
2. If you tried a real task next, what would you ask it to do?
3. What did the result tell you about answer speed? What evidence would you need before trusting the answer?
4. When you picked a model, what told you to choose that one?

Write down whether each task was completed **without help**, **with help**, or **abandoned**.
Any confusion between “estimated to fit,” “ran on my machine,” and “gave a good answer” is a
priority finding. So is any point where the person believes the benchmark typed or checked their own work.

## Check setup and recovery

- With an isolated Ollama server connected, stop it before clicking Run my first test.
  Check that the failed result explains how to reconnect and the header changes to
  Ollama not connected. Reopen the server, wait for the model to return in Overview
  and run the test again without restarting the dashboard.

- With Ollama offline, open Models and Model quality. Follow each setup link back to
  Overview. Confirm that you can tell whether to install Ollama, open it or get a model.
- Complete a speed test with Ollama. In Model quality, select LM Studio. Return to Speed
  test and use the Ollama result's five-check button. Verify that the quality report
  names Ollama and the same model you timed.
- In Learn, set context usage to 4,000 and check that no tokens remain. Try 7 billion
  parameters at four and eight bits. Expect 3.5 and 7 GB for the numbers alone.
  Move the GPU slider between its endpoints. Both parts should always total 3 GiB.

- From Overview, choose Basalt. Return to Overview and choose another local server.
  Check that the server selector now shows “llama.cpp or custom” and any Basalt answers
  are hidden. Go back and choose Basalt again to check the reverse path.
- With Ollama idle and a model installed, select the same model twice in Model quality.
  Collapse the comparison settings. The explanation should still be visible and the run
  button disabled. Choose “No second model” and check that the message disappears and
  the button works again.

## First-time feedback session

Invite three first-time users per platform. Let each person work independently. Ask
permission before taking notes. Use participant numbers instead of names. Skip screen
recording and private prompts. The participant decides whether to share their answers.

> Can you find a model you would try on your computer, tell me what it would download,
> and check how well it follows instructions? Stop before any download you do not want.
> What does the result tell you? What are you still unsure about?

Do not coach someone through a stuck step until you have noted their first attempt.
Use a five-minute time limit for finding the test. Record download and inference time
separately. A decision to decline a download is different from a setup failure.

After the task, open **Overview → How was your first test?** and offer the text download.
A tester can hand you that file directly. GitHub issues are public and optional.
On Beta 12, ask the two questions below verbally because its dashboard predates the form.

- How far did you get? Setup, picked a model, saw results with help, or understood results alone?
- What did you expect, and what happened?

Record one row per participant. Leave unknown fields blank.

| ID | OS | First click | Found test unaided | Time to find | Knew download size | Explained a result | First obstacle |
| --- | --- | --- | --- | --- | --- | --- | --- |

Report counts alongside the number of people who attempted each step. Keep tests of
the software separate from observations of people. Fix unintended transfers or
misleading results first. Recheck recurring points of confusion with new participants.

## Patterns to look at

- **Local-Bench** puts two actual model answers side by side. Try the same idea in History so a
  user can weigh what the answer said alongside how long they waited. [GitHub screenshots](https://github.com/companionintelligence/Local-Bench#screenshots)
- **llmfit** pairs machine specs with model fit and use cases. LLM Bench can surface one easy
  starting point for a task and let technical users inspect the memory estimate below it. [GitHub project](https://github.com/AlexsJones/llmfit)
- Ask users to pick a small coding task and describe how they would check the answer.
