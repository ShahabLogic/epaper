'use client';

/**
 * /question-bank — the bank, with Slice 3 badges and Slice 4 CRUD, Bloom and SLO.
 *
 * Slice 4 additions visible here:
 *   * filters that compose: chapter, type, Bloom level, SLO, and ownership (my school
 *     vs the shared bank), plus archived rows on request;
 *   * a Bloom meter that compares the bank against the board's own prescribed
 *     cognitive mix rather than just drawing a bar chart;
 *   * per-question actions: Edit / Duplicate (shared rows) / Report / Archive.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { api, auth } from '@/lib/api';
import { clean, isUrdu } from '@/lib/text';
import ProvenanceBadge from '@/components/badge';
import QuestionEditor from '@/components/question-editor';
import FlagDialog from '@/components/flag-dialog';
import { SloProvenanceBadge, type SloSource } from '@/components/slo-provenance';
import type { BloomMeter, ChapterCount, Question, SLO, SloCoverage } from '@/lib/types';
import { BLOOM_LABELS } from '@/lib/types';
import { bank, type SavedSearch } from '@/lib/bank';

const SOURCE_TYPES: [string, string][] = [
  ['', 'Any source'],
  ['authored', 'Authored'],
  ['dataset', 'Dataset (UrduMMLU, CC-BY-4.0)'],
  ['textbook_extract', 'Textbook extract'],
  ['ai_generated', 'AI-generated (unverified)'],
  ['past_paper', 'Past paper'],
  ['model_paper', 'Model paper'],
];

/** D-13: the bank is paged on the server; this is the page size. */
const PAGE_SIZE = 25;

const TYPE_STYLE: Record<string, string> = {
  mcq: 'bg-indigo-100 text-indigo-800',
  short: 'bg-teal-100 text-teal-800',
  long: 'bg-purple-100 text-purple-800',
};
const COGNITIVE_STYLE: Record<string, string> = {
  knowledge: 'bg-slate-200 text-slate-800',
  understanding: 'bg-cyan-100 text-cyan-800',
  application: 'bg-amber-100 text-amber-800',
};
type EditorState = { mode: 'create' | 'edit' | 'duplicate'; question?: Question | null } | null;

export default function QuestionBankPage() {
  const [chapters, setChapters] = useState<ChapterCount[]>([]);
  const [questions, setQuestions] = useState<Question[]>([]);
  /** Total rows matching the filters over the WHOLE bank, reported by the server. */
  const [total, setTotal] = useState(0);
  const [pageNo, setPageNo] = useState(0);
  // Slice 8: certify / undo state for one tag at a time
  const [sloBusy, setSloBusy] = useState<string | null>(null);
  const requestSeq = useRef(0);
  const [slos, setSlos] = useState<SLO[]>([]);
  const [meter, setMeter] = useState<BloomMeter | null>(null);
  const [coverage, setCoverage] = useState<SloCoverage | null>(null);
  const [chapter, setChapter] = useState<number | ''>('');
  const [type, setType] = useState<string>('');
  const [bloom, setBloom] = useState<string>('');
  const [sloCode, setSloCode] = useState<string>('');
  const [ownership, setOwnership] = useState<'all' | 'mine' | 'shared'>('all');
  const [archived, setArchived] = useState(false);
  const [marks, setMarks] = useState<number[]>([]);
  const [sourceType, setSourceType] = useState<string>('');
  const [board, setBoard] = useState<string>('');
  const [year, setYear] = useState<string>('');
  const [topic, setTopic] = useState<string>('');
  const [classLevel, setClassLevel] = useState<number>(9);
  const [subject, setSubject] = useState<string>('Physics');
  const [subjects, setSubjects] = useState<string[]>([]);
  const [topics, setTopics] = useState<string[]>([]);
  const [includePast, setIncludePast] = useState(true);
  const [includeModel, setIncludeModel] = useState(true);
  const [savedSearches, setSavedSearches] = useState<SavedSearch[]>([]);
  const [savedName, setSavedName] = useState('');
  const [savedScope, setSavedScope] = useState<'personal' | 'school'>('personal');
  const [showMeter, setShowMeter] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  // R-66: the marks checkboxes come from the bank, not from a constant.
  const [markChoices, setMarkChoices] = useState<number[]>([]);
  useEffect(() => {
    api.markValues().then(setMarkChoices).catch((e) => setError(e.message));
  }, []);
  const [editor, setEditor] = useState<EditorState>(null);
  const [flagging, setFlagging] = useState<Question | null>(null);
  const [canWrite, setCanWrite] = useState(false);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    setCanWrite(auth.user?.role !== 'student');
    setReady(true);
    bank.savedSearches().then(setSavedSearches).catch(() => undefined);
  }, []);

  const refresh = useCallback(() => {
    // A stale response must never overwrite a newer one (filters can change mid-flight).
    const seq = ++requestSeq.current;
    setLoading(true);
    api
      .questionPage({
        class_level: classLevel,
        subject,
        ...(chapter === '' ? {} : { chapter_no: Number(chapter) }),
        ...(type ? { item_type: type } : {}),
        ...(bloom ? { bloom_level: Number(bloom) } : {}),
        ...(sloCode ? { slo_code: sloCode } : {}),
        ownership,
        ...(archived ? { include_archived: true } : {}),
        ...(marks.length ? { marks } : {}),
        ...(sourceType ? { source_types: [sourceType] } : {}),
        ...(board.trim() ? { board: board.trim() } : {}),
        ...(year.trim() ? { year: Number(year) } : {}),
        ...(topic.trim() ? { topic: topic.trim() } : {}),
        include_past: includePast,
        include_model: includeModel,
        limit: PAGE_SIZE,
        offset: pageNo * PAGE_SIZE,
      })
      .then((page) => {
        if (seq !== requestSeq.current) return;
        setQuestions(page.items);
        setTotal(page.total);
      })
      .catch((e) => {
        if (seq === requestSeq.current) setError(e.message);
      })
      .finally(() => {
        if (seq === requestSeq.current) setLoading(false);
      });
  }, [classLevel, subject, chapter, type, bloom, sloCode, ownership, archived, pageNo, marks, sourceType, board, year, topic, includePast, includeModel]);

  /** The filters as the server stores them. Keys match the saved-search allow-list. */
  const currentFilters = (): Record<string, unknown> => ({
    class_level: classLevel,
    subject,
    ...(chapter === '' ? {} : { chapter_no: Number(chapter) }),
    ...(type ? { item_type: type } : {}),
    ...(bloom ? { bloom_level: Number(bloom) } : {}),
    ...(sloCode ? { slo_code: sloCode } : {}),
    ownership,
    include_archived: archived,
    ...(marks.length ? { marks } : {}),
    ...(sourceType ? { source_types: [sourceType] } : {}),
    ...(board.trim() ? { board: board.trim() } : {}),
    ...(year.trim() ? { year: Number(year) } : {}),
    ...(topic.trim() ? { topic: topic.trim() } : {}),
    include_past: includePast,
    include_model: includeModel,
  });

  const applySaved = (s: SavedSearch) => {
    const f = s.filters as Record<string, unknown>;
    if (typeof f.class_level === 'number') setClassLevel(f.class_level);
    if (typeof f.subject === 'string') setSubject(f.subject);
    setChapter(typeof f.chapter_no === 'number' ? f.chapter_no : '');
    setType(typeof f.item_type === 'string' ? f.item_type : '');
    setBloom(typeof f.bloom_level === 'number' ? String(f.bloom_level) : '');
    setSloCode(typeof f.slo_code === 'string' ? f.slo_code : '');
    setOwnership((f.ownership as 'all' | 'mine' | 'shared') ?? 'all');
    setArchived(Boolean(f.include_archived));
    setMarks(Array.isArray(f.marks) ? (f.marks as number[]) : []);
    setSourceType(Array.isArray(f.source_types) && f.source_types.length ? String(f.source_types[0]) : '');
    setBoard(typeof f.board === 'string' ? f.board : '');
    setYear(typeof f.year === 'number' ? String(f.year) : '');
    setTopic(typeof f.topic === 'string' ? f.topic : '');
    setIncludePast(f.include_past !== false);
    setIncludeModel(f.include_model !== false);
    setPageNo(0);
  };

  const saveSearch = async () => {
    if (!savedName.trim()) return;
    setError(null);
    try {
      const created = await bank.createSavedSearch({ name: savedName.trim(), scope: savedScope, filters: currentFilters() });
      setSavedSearches((prev) => [...prev, created]);
      setSavedName('');
      setNotice(`Saved “${created.name}”.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the search.');
    }
  };

  const onSloToggle = async (qid: number, code: string, action: 'certify' | 'decertify') => {
    setSloBusy(`${qid}:${code}`);
    setError(null);
    try {
      if (action === 'certify') await api.certifySlo(qid, code);
      else await api.decertifySlo(qid, code);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The certification could not be changed.');
    } finally {
      setSloBusy(null);
    }
  };

  // Any filter change goes back to page 1. Filters are kept as they are: the same filter
  // applies to every page, so paging never silently widens or narrows the set.
  const filterKey = [classLevel, subject, chapter, type, bloom, sloCode, ownership, archived].join('|');
  const lastFilterKey = useRef(filterKey);
  useEffect(() => {
    if (lastFilterKey.current !== filterKey) {
      lastFilterKey.current = filterKey;
      setPageNo(0);
    }
  }, [filterKey]);

  useEffect(() => {
    if (ready) refresh();
  }, [ready, refresh]);

  // The Bloom meter and SLO coverage describe the same filtered set the pager counts.
  const meterFilters = useMemo(
    () => ({
      ...(chapter === '' ? {} : { chapter_no: Number(chapter) }),
      ...(type ? { item_type: type } : {}),
      ...(bloom ? { bloom_level: Number(bloom) } : {}),
      ...(sloCode ? { slo_code: sloCode } : {}),
      ownership,
    }),
    [chapter, type, bloom, sloCode, ownership],
  );

  const reloadMeta = useCallback(() => {
    api.bloomMeter(classLevel, subject, meterFilters).then(setMeter).catch(() => undefined);
    api.sloCoverage(classLevel, subject, meterFilters).then(setCoverage).catch(() => undefined);
    api.chapters(classLevel, subject).then(setChapters).catch(() => undefined);
  }, [classLevel, subject, meterFilters]);

  useEffect(() => {
    if (ready) reloadMeta();
  }, [ready, reloadMeta]);

  // Part I cascade: class -> subjects -> (subject) SLOs, chapters and topics.
  useEffect(() => {
    if (!ready) return;
    api
      .subjects(classLevel)
      .then((list) => {
        setSubjects(list);
        setSubject((prev) => (list.includes(prev) ? prev : list[0] ?? ''));
      })
      .catch((e) => setError(e.message));
  }, [ready, classLevel]);

  useEffect(() => {
    if (!ready) return;
    api.slos(classLevel, subject).then(setSlos).catch(() => undefined);
  }, [ready, classLevel, subject]);

  useEffect(() => {
    if (!ready) return;
    if (!subject) {
      // A class with no subjects has no topics; do not ask the server for an empty subject.
      setTopics([]);
      return;
    }
    api
      .topics(classLevel, subject, chapter === '' ? undefined : Number(chapter))
      .then(setTopics)
      .catch(() => undefined);
  }, [ready, classLevel, subject, chapter]);

  function announce(message: string) {
    setNotice(message);
    setEditor(null);
    setFlagging(null);
    refresh();
    reloadMeta();
    window.setTimeout(() => setNotice(null), 6000);
  }

  async function onArchive(q: Question) {
    if (!window.confirm(`Remove ${q.code} from the bank? Papers already generated keep it.`))
      return;
    try {
      const r = await api.archiveQuestion(q.id);
      announce(r.note);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not archive');
    }
  }

  async function onRestore(q: Question) {
    try {
      await api.restoreQuestion(q.id);
      announce(`${q.code} is back in the bank.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not restore');
    }
  }

  const slosForChapter = useMemo(
    () => (chapter === '' ? slos : slos.filter((s) => s.chapter_no === Number(chapter))),
    [slos, chapter],
  );
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const firstRow = total === 0 ? 0 : pageNo * PAGE_SIZE + 1;
  const lastRow = Math.min(total, (pageNo + 1) * PAGE_SIZE);

  if (!ready) return null;

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Question Bank</h1>
          <p className="text-sm text-gray-600">
            Class {classLevel} · {subject || 'no subject'} · {total} {total === 1 ? 'question' : 'questions'} match
            {total > 0 ? ` · showing ${firstRow}–${lastRow}` : ''}
            {coverage ? ` · SLO coverage ${coverage.covered}/${coverage.total_slos}` : ''}
          </p>
        </div>
        <div className="flex gap-2">
          {canWrite && (
            <>
              <button className="btn-primary" onClick={() => setEditor({ mode: 'create' })}>
                New question
              </button>
              <Link href="/question-bank/import" className="btn-ghost">
                Import
              </Link>
            </>
          )}
          <Link href="/dashboard" className="btn-ghost">
            ← Dashboard
          </Link>
        </div>
      </header>

      {error && (
        <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
      )}
      {notice && (
        <p className="mb-4 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
          {notice}
        </p>
      )}

      {/*
        Shared-content banner.

        On a fresh seed every one of the 137 rows is shared, so the bank offers
        no Edit button at all — only "Duplicate into my school". That is correct
        (you cannot edit another school's, or the project's, questions) but it
        reads as broken rather than as read-only, because nothing says so. The
        banner appears only when there is a shared row actually on screen, so it
        disappears once a teacher filters to their own questions and stops
        telling them something untrue.
      */}
      {canWrite && questions.some((q) => !q.editable) && (
        <p className="mb-4 rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900">
          These are shared board questions. Click{' '}
          <strong>Duplicate into my school</strong> to edit your own copy.
        </p>
      )}

      {/* ------------------------------------------------ Bloom meter */}
      {meter && (
        <section className="card mb-5 p-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-gray-600">
              Bloom meter
            </h2>
            <button className="text-xs text-sky-700 underline" onClick={() => setShowMeter(!showMeter)}>
              {showMeter ? 'hide' : 'show'}
            </button>
          </div>
          {showMeter && (
            <>
              <div className="mt-2 space-y-1">
                {meter.rows.map((row) => (
                  <div key={row.level} className="flex items-center gap-2">
                    <span className="w-24 text-xs text-gray-600">
                      {row.level} · {row.label}
                    </span>
                    <div className="h-3 flex-1 overflow-hidden rounded bg-gray-100">
                      <div
                        className={`h-full ${
                          COGNITIVE_STYLE[row.cognitive_level]?.split(' ')[0] ?? 'bg-gray-300'
                        }`}
                        style={{ width: `${row.share * 100}%` }}
                      />
                    </div>
                    <span className="w-24 text-right text-xs text-gray-500">
                      {row.count} ({Math.round(row.share * 100)}%)
                    </span>
                  </div>
                ))}
              </div>
              <div className="mt-3 grid gap-2 text-xs sm:grid-cols-3">
                {Object.entries(meter.board_target).map(([level, target]) => {
                  const boardTotal = Object.values(meter.board_target).reduce((a, b) => a + b, 0);
                  const ours = meter.rows
                    .filter((r) => r.cognitive_level === level)
                    .reduce((a, b) => a + b.count, 0);
                  const delta = meter.total ? ours / meter.total - target / boardTotal : 0;
                  return (
                    <div key={level} className="rounded border border-gray-200 p-2">
                      <p className="font-medium capitalize text-gray-700">{level}</p>
                      <p className="text-gray-500">
                        board {Math.round((target / boardTotal) * 100)}% · ours{' '}
                        {meter.total ? Math.round((ours / meter.total) * 100) : 0}%
                      </p>
                      <p className={delta >= 0 ? 'text-emerald-700' : 'text-red-700'}>
                        {delta >= 0 ? '+' : ''}
                        {Math.round(delta * 100)} pts
                      </p>
                    </div>
                  );
                })}
              </div>
              <p className="mt-2 text-sm text-gray-700">{meter.verdict}</p>
              <p className="mt-1 text-[11px] text-gray-500">{meter.board_target_source}</p>
            </>
          )}
        </section>
      )}

      {/* ------------------------------------------------ filters */}
      <section className="card mb-5 p-4">
        <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <label className="label" htmlFor="class-f">Class</label>
            <select
              id="class-f"
              className="input"
              value={classLevel}
              onChange={(e) => {
                setClassLevel(Number(e.target.value));
                setSubject('');
                setChapter('');
                setTopic('');
                setSloCode('');
                setPageNo(0);
              }}
            >
              {Array.from({ length: 12 }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  Class {n}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="subject-f">Subject</label>
            <select
              id="subject-f"
              className="input"
              value={subject}
              disabled={subjects.length === 0}
              onChange={(e) => {
                setSubject(e.target.value);
                setChapter('');
                setTopic('');
                setSloCode('');
                setPageNo(0);
              }}
            >
              {subjects.length === 0 && <option value="">No subjects in this class</option>}
              {subjects.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="chapter">Chapter</label>
            <select
              id="chapter"
              className="input"
              value={chapter}
              onChange={(e) => {
                setChapter(e.target.value === '' ? '' : Number(e.target.value));
                setTopic('');
                setSloCode('');
              }}
            >
              <option value="">All chapters</option>
              {chapters.map((c) => (
                <option key={c.chapter_no} value={c.chapter_no}>
                  Ch {c.chapter_no} ({c.count})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="type">Type</label>
            <select id="type" className="input" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">All types</option>
              <option value="mcq">MCQ</option>
              <option value="short">Short</option>
              <option value="long">Long</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="bloom">Bloom level</label>
            <select id="bloom" className="input" value={bloom} onChange={(e) => setBloom(e.target.value)}>
              <option value="">Any level</option>
              {Object.entries(BLOOM_LABELS).map(([n, label]) => (
                <option key={n} value={n}>
                  {n} · {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="slo">SLO</label>
            <select id="slo" className="input" value={sloCode} onChange={(e) => setSloCode(e.target.value)}>
              <option value="">Any SLO</option>
              {slosForChapter.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.code} — {s.text_en.slice(0, 42)}
                  {s.text_en.length > 42 ? '…' : ''}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="ownership">Source</label>
            <select
              id="ownership"
              className="input"
              value={ownership}
              onChange={(e) => setOwnership(e.target.value as 'all' | 'mine' | 'shared')}
            >
              <option value="all">Everything</option>
              <option value="mine">My school&apos;s own</option>
              <option value="shared">Shared bank</option>
            </select>
          </div>
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm text-gray-700">
          <input
            type="checkbox"
            checked={archived}
            onChange={(e) => setArchived(e.target.checked)}
          />
          Include archived questions
        </label>

        <div className="mt-4 grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
          <fieldset className="sm:col-span-2 lg:col-span-2">
            <legend className="label">Marks</legend>
            <div className="flex flex-wrap gap-3 text-sm">
              {markChoices.map((m) => (
                <label key={m} className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    checked={marks.includes(m)}
                    onChange={(e) => {
                      setMarks((prev) => (e.target.checked ? [...prev, m] : prev.filter((x) => x !== m)));
                      setPageNo(0);
                    }}
                  />
                  {m}
                </label>
              ))}
            </div>
          </fieldset>
          <div>
            <label className="label" htmlFor="src-type">Source type</label>
            <select id="src-type" className="input" value={sourceType} onChange={(e) => { setSourceType(e.target.value); setPageNo(0); }}>
              {SOURCE_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="board-f">Board</label>
            <input id="board-f" className="input" value={board} onChange={(e) => { setBoard(e.target.value); setPageNo(0); }} />
          </div>
          <div>
            <label className="label" htmlFor="year-f">Year</label>
            <input id="year-f" className="input" inputMode="numeric" value={year} onChange={(e) => { setYear(e.target.value.replace(/\D/g, '').slice(0, 4)); setPageNo(0); }} />
          </div>
          <div>
            <label className="label" htmlFor="topic-f">Topic</label>
            <select id="topic-f" className="input" value={topic} onChange={(e) => { setTopic(e.target.value); setPageNo(0); }}>
              <option value="">All topics</option>
              {topics.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-5 text-sm text-gray-700">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={includePast} onChange={(e) => { setIncludePast(e.target.checked); setPageNo(0); }} />
            Include past papers
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={includeModel} onChange={(e) => { setIncludeModel(e.target.checked); setPageNo(0); }} />
            Include model papers
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-end gap-3 border-t pt-3">
          <div>
            <label className="label" htmlFor="saved-pick">My Search</label>
            <select
              id="saved-pick"
              className="input"
              value=""
              onChange={(e) => {
                const s = savedSearches.find((x) => String(x.id) === e.target.value);
                if (s) applySaved(s);
              }}
            >
              <option value="">Apply a saved search…</option>
              {savedSearches.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.scope === 'school' ? 'school' : 'mine'})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="saved-name">Save current filters as</label>
            <input id="saved-name" className="input" value={savedName} onChange={(e) => setSavedName(e.target.value)} placeholder="e.g. Physics 2-mark MCQs" />
          </div>
          {canWrite ? (
            <div>
              <label className="label" htmlFor="saved-scope">Visible to</label>
              <select id="saved-scope" className="input" value={savedScope} onChange={(e) => setSavedScope(e.target.value as 'personal' | 'school')}>
                <option value="personal">Only me</option>
                <option value="school">Whole school</option>
              </select>
            </div>
          ) : null}
          <button type="button" className="btn-primary" onClick={saveSearch} disabled={!savedName.trim()}>
            Save search
          </button>
        </div>
      </section>

      {/* ------------------------------------------------ results */}
      {loading ? (
        <p className="text-sm text-gray-500">Loading…</p>
      ) : questions.length === 0 ? (
        <p className="text-sm text-gray-500">No questions match this filter.</p>
      ) : (
        <ol className="space-y-3">
          {questions.map((q, i) => (
            <li key={q.id} className={`card p-4 ${q.archived ? 'opacity-60' : ''}`}>
              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                <span className="font-mono text-gray-500">{q.code}</span>
                <span className={`badge ${TYPE_STYLE[q.item_type]}`}>
                  {q.item_type.toUpperCase()}
                </span>
                <ProvenanceBadge badge={q.badge} />
                <span className="badge bg-gray-100 text-gray-700">
                  Ch {q.chapter_no} · {q.chapter_title}
                </span>
                <span className="badge bg-gray-100 text-gray-700">{q.marks} mark{q.marks === 1 ? '' : 's'}</span>
                <span className="badge bg-gray-100 text-gray-700">
                  Bloom {q.bloom_level} · {BLOOM_LABELS[q.bloom_level]}
                </span>
                {q.slo_codes.map((c) => (
                  <span key={c} className="badge bg-cyan-50 text-cyan-800">
                    {c}
                  </span>
                ))}
                {/* Slice 8: each tag as this school sees it. Only a SchoolAdmin can certify. */}
                {q.slo_tags && q.slo_tags.length > 0 ? (
                  q.slo_tags.map((t) => {
                    const busy = sloBusy === `${q.id}:${t.code}`;
                    return (
                      <span key={`tag-${t.code}`} className="inline-flex flex-wrap items-center gap-1" data-testid="slo-tag" data-slo-code={t.code}>
                        <SloProvenanceBadge source={t.source} school={auth.user?.school_name} />
                        {auth.user?.role === 'school_admin' && t.source === 'inferred' && (
                          <button type="button" className="btn-ghost px-2 py-0.5 text-xs" data-testid="certify-slo"
                            disabled={busy} onClick={() => onSloToggle(q.id, t.code, 'certify')}>
                            {busy ? 'Saving…' : `Certify ${t.code}`}
                          </button>
                        )}
                        {auth.user?.role === 'school_admin' && t.source === 'school_certified' && (
                          <button type="button" className="btn-ghost px-2 py-0.5 text-xs" data-testid="decertify-slo"
                            disabled={busy} onClick={() => onSloToggle(q.id, t.code, 'decertify')}>
                            {busy ? 'Saving…' : `Undo certification of ${t.code}`}
                          </button>
                        )}
                      </span>
                    );
                  })
                ) : (
                  (q.slo_sources ?? []).map((src) => (
                    <SloProvenanceBadge key={`src-${src}`} source={src as SloSource} />
                  ))
                )}
                {q.tags?.map((t) => (
                  <span key={t} className="badge bg-gray-100 text-gray-600">
                    #{t}
                  </span>
                ))}
                {q.open_flags > 0 && (
                  <span className="badge bg-red-100 text-red-800">
                    {q.open_flags} open flag{q.open_flags === 1 ? '' : 's'} · held from new papers
                  </span>
                )}
                {q.archived && <span className="badge bg-gray-200 text-gray-700">archived</span>}
                {q.school_id !== null && (
                  <span className="badge bg-violet-50 text-violet-800">your school</span>
                )}
              </div>

              <p className="mb-1 text-xs font-semibold text-gray-400">{i + 1}.</p>
              {isUrdu(q.stem_ur) && <p className="urdu mb-2">{clean(q.stem_ur)}</p>}
              {q.stem_en && <p className="mb-2 text-sm text-gray-900">{clean(q.stem_en)}</p>}

              {q.options.length > 0 && (
                <ul
                  className="mb-2 grid gap-1 sm:grid-cols-2"
                  dir={isUrdu(q.stem_ur) ? 'rtl' : 'ltr'}
                >
                  {q.options.map((o) => (
                    <li
                      key={o.label}
                      className={`rounded px-2 py-1 text-sm ${
                        o.is_correct ? 'bg-emerald-50 font-medium text-emerald-900' : 'text-gray-700'
                      }`}
                    >
                      ({o.label}){' '}
                      {isUrdu(o.text) ? (
                        <span className="urdu inline-block">{clean(o.text)}</span>
                      ) : (
                        clean(o.text)
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {q.answer_en && (
                <p className="mb-2 text-xs text-gray-600">
                  <span className="font-semibold">Answer:</span> {clean(q.answer_en)}
                </p>
              )}

              {canWrite && (
                <div className="mt-2 flex flex-wrap gap-2 border-t border-gray-100 pt-2">
                  {q.editable ? (
                    <>
                      <button className="btn-ghost" onClick={() => setEditor({ mode: 'edit', question: q })}>
                        Edit
                      </button>
                      {q.archived ? (
                        <button className="btn-ghost" onClick={() => void onRestore(q)}>
                          Restore
                        </button>
                      ) : (
                        <button className="btn-ghost" onClick={() => void onArchive(q)}>
                          Archive
                        </button>
                      )}
                    </>
                  ) : (
                    <button
                      className="btn-ghost"
                      onClick={() => setEditor({ mode: 'duplicate', question: q })}
                    >
                      Duplicate into my school
                    </button>
                  )}
                  <button className="btn-ghost" onClick={() => setFlagging(q)}>
                    Report a problem
                  </button>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}

      {/* ------------------------------------------------ pager (D-13) */}
      {!loading && total > PAGE_SIZE && (
        <nav className="mt-5 flex flex-wrap items-center justify-between gap-3 text-sm" aria-label="Question bank pages">
          <p className="text-gray-600" data-testid="bank-pager-status">
            Page {pageNo + 1} of {pageCount} · {total} matching the filters
          </p>
          <div className="flex gap-2">
            <button
              className="btn-ghost"
              disabled={pageNo === 0}
              onClick={() => setPageNo((n) => Math.max(0, n - 1))}
              data-testid="bank-prev"
            >
              ← Previous
            </button>
            <button
              className="btn-ghost"
              disabled={pageNo + 1 >= pageCount}
              onClick={() => setPageNo((n) => Math.min(pageCount - 1, n + 1))}
              data-testid="bank-next"
            >
              Next →
            </button>
          </div>
        </nav>
      )}

      {editor && (
        <QuestionEditor
          mode={editor.mode}
          question={editor.question}
          onClose={() => setEditor(null)}
          onSaved={announce}
        />
      )}
      {flagging && (
        <FlagDialog question={flagging} onClose={() => setFlagging(null)} onFlagged={announce} />
      )}
    </main>
  );
}
