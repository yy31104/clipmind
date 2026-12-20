# First-use test

No independent-user results have been collected for this preview. Browser automation checks the controls only.

## Participant

Open `site/index.html` from a checkout or `index.html` from the extracted [demo bundle](FIRST_VIDEO.md). Expand **Try a second example** and choose **Try a usability task**. Read the two prompts and select **Start**. Stop whenever you like. **Finish & save JSON** downloads a summary. **Discard** clears the session. No response goes to a server. Inspect the file before choosing whether to share it.

## Observer

Recruit at least five people unfamiliar with the app who consent to the task. Avoid showing them the solutions. Use a fresh browser context for each trial, let the participant start without hints and record whether assistance was needed. Count abandoned or assisted trials in the denominator. The trial measures two specific hit clicks on a scripted lesson. It does not test extraction or indicate whether a person understood the result.

For the desktop app, ask the participant to import a video they own, choose a single output, find a word and save notes. Record install failures and points of confusion separately. Do not collect recordings, captions, paths, personal details or screen captures.

## Report

The download includes the sample id, clicks, elapsed seconds and two outcome flags. Report the total invited, started, abandoned, assisted, and completed without help. Show completion counts for both tasks and the median duration for successful unaided trials. Give the OS and app build as group context. Keep all raw responses private.

For a local summary, create a private folder with two subfolders, `solo` and `assisted`. Save one consented response per person in the appropriate folder. Remove duplicates. Count started trials without a receipt separately, including withdrawals only where the participant consents to a count. Keep the trial list outside the checkout.

```sh
python scripts/summarize_user_test.py TRIAL_FOLDER --invited N --abandoned M
```

Replace N with invitations and M with started trials that have no receipt. The script prints counts and a median. It cannot verify independence or deduplicate people. Report task hits as clicks, including assisted hits. The unaided fraction counts only unassisted trials with both hits over all started trials.
