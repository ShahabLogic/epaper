'use client';

/**
 * /tools/omr — the standalone OMR sheet builder (MEGA-TURN #5, Phase E).
 * Pick a question count and the options; the server draws an A4 sheet (PDF or PNG).
 * The sheet itself has no JavaScript: it is drawn by the server.
 */
import { useEffect, useState } from 'react';
import Nav from '@/components/nav';
import { auth } from '@/lib/api';
import { bank } from '@/lib/bank';

export default function OmrToolPage() {
  const [questions, setQuestions] = useState(20);
  const [choices, setChoices] = useState<4 | 5>(4);
  const [studentInfo, setStudentInfo] = useState(true);
  const [style, setStyle] = useState<'circle' | 'circle_letter' | 'filled_oval'>('circle');
  const [format, setFormat] = useState<'pdf' | 'png'>('pdf');
  const [schoolName, setSchoolName] = useState('');
  const [examTitle, setExamTitle] = useState('Examination');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!auth.token) window.location.href = '/login';
  }, []);

  const valid = Number.isInteger(questions) && questions >= 1 && questions <= 100;

  const generate = async () => {
    if (!valid) {
      setError('Enter a question count from 1 to 100.');
      return;
    }
    setBusy(true);
    setError(null);
    const q = new URLSearchParams({
      questions: String(questions),
      choices: String(choices),
      student_info: String(studentInfo),
      bubble_style: style,
      format,
      exam_title: examTitle,
      school_name: schoolName,
    });
    try {
      await bank.openOmrSheet(`/api/tools/omr-sheet?${q.toString()}`, `omr-${questions}q.${format}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not build the sheet.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto max-w-3xl p-6">
      <Nav title="OMR answer sheet" subtitle="Build a printable sheet by question count" />
      <section className="card space-y-4 p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="omr-q">Number of questions (1–100)</label>
            <input id="omr-q" className="input" type="number" min={1} max={100} value={questions}
              onChange={(e) => setQuestions(Number(e.target.value))} />
          </div>
          <div>
            <label className="label" htmlFor="omr-c">Choices per question</label>
            <select id="omr-c" className="input" value={choices} onChange={(e) => setChoices(Number(e.target.value) as 4 | 5)}>
              <option value={4}>4 (A–D)</option>
              <option value={5}>5 (A–E)</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="omr-style">Bubble style</label>
            <select id="omr-style" className="input" value={style} onChange={(e) => setStyle(e.target.value as typeof style)}>
              <option value="circle">Circle</option>
              <option value="circle_letter">Circle with letter</option>
              <option value="filled_oval">Filled oval</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="omr-format">File format</label>
            <select id="omr-format" className="input" value={format} onChange={(e) => setFormat(e.target.value as 'pdf' | 'png')}>
              <option value="pdf">PDF (A4)</option>
              <option value="png">PNG image</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="omr-school">School name (header)</label>
            <input id="omr-school" className="input" value={schoolName} onChange={(e) => setSchoolName(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="omr-title">Exam name (header)</label>
            <input id="omr-title" className="input" value={examTitle} onChange={(e) => setExamTitle(e.target.value)} />
          </div>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={studentInfo} onChange={(e) => setStudentInfo(e.target.checked)} />
          Include the student block (roll-number grid, name, class, signature)
        </label>
        {error ? <p className="text-sm text-red-700">{error}</p> : null}
        <button className="btn-primary" type="button" onClick={generate} disabled={busy || !valid}>
          {busy ? 'Building…' : 'Build sheet'}
        </button>
      </section>
    </main>
  );
}
