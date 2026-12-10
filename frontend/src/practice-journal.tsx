import {useState, type FormEvent} from 'react';
import {guidedExample as example} from './guided-example-data';
import {formatReturn} from './pair-evidence';

type JournalEntry = {
  savedAt: string;
  prediction: string;
  changeOfMind: string;
  revealed: boolean;
};

const storageKey = 'mercury:practice-journal:' + example.id;

function readJournal(): JournalEntry | null {
  try {
    const entry: Partial<JournalEntry> | null = JSON.parse(localStorage.getItem(storageKey) ?? 'null');
    if (entry && typeof entry.savedAt === 'string' && Number.isFinite(Date.parse(entry.savedAt))
      && typeof entry.prediction === 'string' && typeof entry.changeOfMind === 'string'
      && typeof entry.revealed === 'boolean') {
      return {savedAt: entry.savedAt, prediction: entry.prediction, changeOfMind: entry.changeOfMind,
        revealed: entry.revealed};
    }
  } catch {
    // The lesson still works if the browser denies access or the saved entry is unreadable.
  }
  return null;
}

export function PracticeJournal({openPaperPortfolio}: {openPaperPortfolio: () => void}) {
  const [entry, setEntry] = useState(readJournal);
  const [feedback, setFeedback] = useState('');

  function save(next: JournalEntry) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
      setFeedback('');
    } catch {
      setFeedback('Browser storage is unavailable. You can use the journal until you leave this screen.');
    }
    setEntry(next);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const prediction = String(data.get('prediction') ?? '').trim();
    const changeOfMind = String(data.get('change_of_mind') ?? '').trim();
    if (!prediction || !changeOfMind) {
      setFeedback('Write an answer to both questions before you save.');
      return;
    }
    const alreadySaved = readJournal();
    if (alreadySaved) {
      setEntry(alreadySaved);
      setFeedback('Showing the prediction already saved in this browser.');
      return;
    }
    save({savedAt: new Date().toISOString(), prediction, changeOfMind, revealed: false});
  }

  const outcome = example.featured;
  return <section className="practice-journal">
    <h3>Practice journal</h3>
    {entry ? <>
      <p>Prediction recorded on <time dateTime={entry.savedAt}>{new Date(entry.savedAt).toLocaleString()}</time>.</p>
      <dl>
        <dt>What you expected</dt><dd>{entry.prediction}</dd>
        <dt>What would change your mind</dt><dd>{entry.changeOfMind}</dd>
      </dl>
      {entry.revealed ? <>
        <h4>Simulated outcome</h4>
        <p>From the opening price on {outcome.entry} to the opening price on {outcome.exit}.</p>
        <dl className="backtest-metrics">
          <div><dt>{example.stock} after costs</dt><dd>{formatReturn(outcome.net_return)}</dd></div>
          <div><dt>SPY before costs</dt><dd>{formatReturn(outcome.spy_return)}</dd></div>
          <div><dt>Gap narrowed</dt><dd>{outcome.spread_narrowed ? 'Yes' : 'No'}</dd></div>
        </dl>
        <p>Compare the result with what you wrote before you saw it.</p>
        <button type="button" onClick={openPaperPortfolio}>Open paper portfolio</button>
      </> : <button type="button" onClick={() => save({...entry, revealed: true})}>Reveal simulated outcome</button>}
    </> : <>
      <p>Record what you think will happen over the next {example.horizon} trading days, then see the result. Your journal is saved in this browser.</p>
      <form onSubmit={submit}>
        <label>What do you expect to happen?<textarea name="prediction" rows={3} required/></label>
        <label>What would change your mind?<textarea name="change_of_mind" rows={3} required/></label>
        <button type="submit">Save prediction</button>
      </form>
    </>}
    {feedback && <p role="status">{feedback}</p>}
  </section>;
}
