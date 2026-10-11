'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { api, auth } from '@/lib/api';
import Nav from '@/components/nav';
import type { ChapterCount, Paper, Pattern, Question, SchemeStatus } from '@/lib/types';
import { clean, isUrdu } from '@/lib/text';

// ---------------------------------------------------------------------------
// Board definitions with jurisdiction details and colors
// ---------------------------------------------------------------------------
export type BoardItem = {
  id: string;
  name: string;
  urduName: string;
  code: string;
  districts: string;
  accent: string;
  badge: string;
  icon: string;
};

const BOARDS: BoardItem[] = [
  {
    id: 'bise-lahore',
    name: 'BISE Lahore',
    urduName: 'لاہور بورڈ',
    code: 'LHR',
    districts: 'Lahore, Kasur, Sheikhupura, Nankana Sahib',
    accent: 'from-emerald-600 to-teal-700',
    badge: '1.2M+ Candidates',
    icon: '🏛️',
  },
  {
    id: 'bise-rawalpindi',
    name: 'BISE Rawalpindi & Attock',
    urduName: 'راولپنڈی و اٹک بورڈ',
    code: 'RWP',
    districts: 'Rawalpindi, Attock, Chakwal, Jhelum',
    accent: 'from-sky-600 to-blue-700',
    badge: 'Standard TOS Authority',
    icon: '⛰️',
  },
  {
    id: 'bise-faisalabad',
    name: 'BISE Faisalabad',
    urduName: 'فیصل آباد بورڈ',
    code: 'FSD',
    districts: 'Faisalabad, Jhang, Toba Tek Singh, Chiniot',
    accent: 'from-amber-600 to-orange-700',
    badge: 'Central Punjab',
    icon: '🏭',
  },
  {
    id: 'bise-gujranwala',
    name: 'BISE Gujranwala',
    urduName: 'گوجرانوالہ بورڈ',
    code: 'GRW',
    districts: 'Gujranwala, Gujrat, Sialkot, Narowal, Hafizabad, Mandi Bahauddin',
    accent: 'from-indigo-600 to-purple-700',
    badge: 'Industrial Triangle',
    icon: '🛡️',
  },
  {
    id: 'bise-multan',
    name: 'BISE Multan',
    urduName: 'ملتان بورڈ',
    code: 'MUL',
    districts: 'Multan, Khanewal, Vehari, Lodhran',
    accent: 'from-rose-600 to-pink-700',
    badge: 'South Punjab Central',
    icon: '☀️',
  },
  {
    id: 'bise-sahiwal',
    name: 'BISE Sahiwal',
    urduName: 'ساہیوال بورڈ',
    code: 'SWL',
    districts: 'Sahiwal, Okara, Pakpattan',
    accent: 'from-violet-600 to-fuchsia-700',
    badge: 'Canal Colony Zone',
    icon: '🌾',
  },
  {
    id: 'bise-sargodha',
    name: 'BISE Sargodha',
    urduName: 'سرگودھا بورڈ',
    code: 'SGD',
    districts: 'Sargodha, Khushab, Mianwali, Bhakkar',
    accent: 'from-teal-600 to-emerald-700',
    badge: 'Shaheen Division',
    icon: '🦅',
  },
  {
    id: 'bise-bahawalpur',
    name: 'BISE Bahawalpur',
    urduName: 'بہاولپور بورڈ',
    code: 'BWP',
    districts: 'Bahawalpur, Bahawalnagar, Rahim Yar Khan',
    accent: 'from-yellow-600 to-amber-700',
    badge: 'Historic Principality',
    icon: '🏰',
  },
  {
    id: 'bise-dgkhan',
    name: 'BISE D.G. Khan',
    urduName: 'ڈی جی خان بورڈ',
    code: 'DGK',
    districts: 'Dera Ghazi Khan, Layyah, Muzaffargarh, Rajanpur',
    accent: 'from-stone-600 to-slate-800',
    badge: 'Derajat Division',
    icon: '🌴',
  },
  {
    id: 'fbise-federal',
    name: 'FBISE Federal Board',
    urduName: 'وفاقی بورڈ اسلام آباد',
    code: 'ISB',
    districts: 'Islamabad Capital Territory, Cantt / Garrisons & Overseas',
    accent: 'from-blue-700 to-slate-900',
    badge: 'National Syllabus',
    icon: '🇵🇰',
  },
  {
    id: 'bise-punjab',
    name: 'Unified Punjab Board (PB-BISE)',
    urduName: 'تمام پنجاب بورڈز (مشترکہ نصاب)',
    code: 'PB',
    districts: 'All 9 Boards of Punjab Uniform Scheme',
    accent: 'from-emerald-700 to-emerald-900',
    badge: 'Universal Scheme 2026',
    icon: '📖',
  },
];

// ---------------------------------------------------------------------------
// Class definitions
// ---------------------------------------------------------------------------
export type ClassItem = {
  level: number;
  name: string;
  urduName: string;
  tag: string;
  desc: string;
  icon: string;
};

const CLASSES: ClassItem[] = [
  {
    level: 9,
    name: 'Class 9',
    urduName: 'نہم (نائن)',
    tag: 'Matric Part I / SSC-I',
    desc: 'Punjab Textbook Board 9th Grade curriculum',
    icon: '📘',
  },
  {
    level: 10,
    name: 'Class 10',
    urduName: 'دہم (ٹینتھ)',
    tag: 'Matric Part II / SSC-II',
    desc: 'Punjab Board 10th Grade Matriculation final exam',
    icon: '📗',
  },
  {
    level: 11,
    name: 'Class 11',
    urduName: 'گیارہویں (فرسٹ ایئر)',
    tag: 'Inter Part I / HSSC-I / FSc-I',
    desc: 'College 1st Year (Pre-Medical, Pre-Engineering, ICS, FA)',
    icon: '🎓',
  },
  {
    level: 12,
    name: 'Class 12',
    urduName: 'بارہویں (سیکنڈ ایئر)',
    tag: 'Inter Part II / HSSC-II / FSc-II',
    desc: 'College 2nd Year Higher Secondary Certificate exam',
    icon: '🏛️',
  },
];

// ---------------------------------------------------------------------------
// Subject definitions
// ---------------------------------------------------------------------------
const SUBJECT_META: Record<string, { urdu: string; icon: string; color: string }> = {
  Physics: { urdu: 'طبیعیات', icon: '⚛️', color: 'from-sky-500 to-indigo-600' },
  Chemistry: { urdu: 'کیمیاء', icon: '🧪', color: 'from-emerald-500 to-teal-700' },
  Biology: { urdu: 'حیاتیات', icon: '🧬', color: 'from-teal-500 to-cyan-700' },
  Mathematics: { urdu: 'ریاضی', icon: '📐', color: 'from-amber-500 to-orange-600' },
  'Computer Science': { urdu: 'کمپیوٹر سائنس', icon: '💻', color: 'from-blue-500 to-violet-700' },
  English: { urdu: 'انگریزی', icon: '📖', color: 'from-purple-500 to-pink-600' },
  Urdu: { urdu: 'اردو لازمی', icon: '✍️', color: 'from-rose-500 to-red-700' },
  Islamiat: { urdu: 'اسلامیات لازمی', icon: '🕌', color: 'from-emerald-600 to-green-800' },
  'Pakistan Studies': { urdu: 'مطالعہ پاکستان', icon: '🇵🇰', color: 'from-green-600 to-emerald-900' },
};

// ---------------------------------------------------------------------------
// Question Types
// ---------------------------------------------------------------------------
export type TypeFilter = 'all' | 'mcq' | 'short' | 'long';

const TYPE_OPTIONS: { id: TypeFilter; name: string; urduName: string; defaultMarks: number; desc: string; icon: string }[] = [
  { id: 'all', name: 'All Types', urduName: 'تمام سوالات', defaultMarks: 0, desc: 'View all questions in chapter', icon: '✨' },
  { id: 'mcq', name: 'MCQs', urduName: 'کثیر الانتخابی سوالات', defaultMarks: 1, desc: '1 Mark · 4 Options (A, B, C, D)', icon: '🔘' },
  { id: 'short', name: 'Short Questions', urduName: 'مختصر سوالات', defaultMarks: 2, desc: '2 or 3 Marks conceptual questions', icon: '📝' },
  { id: 'long', name: 'Long Questions', urduName: 'تفصیلی و انشائیہ سوالات', defaultMarks: 5, desc: '4, 5, or 8 Marks detailed & numericals', icon: '📄' },
];

export type SelectedQuestionItem = {
  question: Question;
  marks: number;
};

export default function DashboardPage() {
  // Navigation / Stepper state
  // 1 = Board, 2 = Class, 3 = Subject, 4 = Chapter, 5 = Type & Marks, 6 = Studio Picker
  const [step, setStep] = useState<number>(1);
  const [mode, setMode] = useState<'studio' | 'pattern'>('studio');

  // Selections
  const [selectedBoard, setSelectedBoard] = useState<string>('bise-lahore');
  const [selectedClass, setSelectedClass] = useState<number>(9);
  const [selectedSubject, setSelectedSubject] = useState<string>('Physics');
  const [selectedChapter, setSelectedChapter] = useState<number | 'all'>('all');
  const [selectedType, setSelectedType] = useState<TypeFilter>('all');
  const [selectedMarksFilter, setSelectedMarksFilter] = useState<number | null>(null);

  // Studio Tray: questions chosen for this paper
  const [paperTray, setPaperTray] = useState<SelectedQuestionItem[]>([]);

  // Paper header metadata
  const [schoolName, setSchoolName] = useState(() => auth.user?.school_name || 'Shaheen Academy, Lahore');
  const [sessionLabel, setSessionLabel] = useState('1st Term Examination 2026');
  const [watermarkText, setWatermarkText] = useState('SHAHEEN ACADEMY');
  const [showAnswerKey, setShowAnswerKey] = useState(true);
  const [durationMinutes, setDurationMinutes] = useState(60);

  // Data loaded from backend
  const [subjectsList, setSubjectsList] = useState<string[]>([]);
  const [chaptersList, setChaptersList] = useState<ChapterCount[]>([]);
  const [questionsList, setQuestionsList] = useState<Question[]>([]);
  const [loadingQuestions, setLoadingQuestions] = useState(false);
  const [recentPapers, setRecentPapers] = useState<Paper[]>([]);
  const [patterns, setPatterns] = useState<Pattern[]>([]);
  const [selectedPatternCode, setSelectedPatternCode] = useState<string | null>(null);

  // UI state
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [showTrayDrawer, setShowTrayDrawer] = useState(false);
  const [showPreviewModal, setShowPreviewModal] = useState(false);

  // Initial Auth & Load
  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    if (auth.user?.role === 'super_admin') {
      window.location.href = '/super';
      return;
    }
    setReady(true);

    // Load recent papers
    api.papers().then(setRecentPapers).catch(() => undefined);

    // Load patterns for alternative tab
    api.patterns().then((ps) => {
      setPatterns(ps);
      setSelectedPatternCode(ps.find((p) => p.is_default)?.code ?? ps[0]?.code ?? null);
    }).catch(() => undefined);
  }, []);

  // When class changes, fetch subjects
  useEffect(() => {
    if (!ready) return;
    api.subjects(selectedClass).then((subs) => {
      setSubjectsList(subs.length > 0 ? subs : ['Physics', 'Chemistry', 'Biology', 'Mathematics', 'Computer Science', 'English', 'Urdu', 'Islamiat']);
      if (subs.length > 0 && !subs.includes(selectedSubject)) {
        setSelectedSubject(subs[0]);
      }
    }).catch(() => {
      setSubjectsList(['Physics', 'Chemistry', 'Biology', 'Mathematics', 'Computer Science', 'English', 'Urdu', 'Islamiat']);
    });
  }, [ready, selectedClass]);

  // When class or subject changes, fetch chapters
  useEffect(() => {
    if (!ready) return;
    api.chapters(selectedClass, selectedSubject).then((chaps) => {
      setChaptersList(chaps);
      if (chaps.length > 0 && selectedChapter !== 'all' && !chaps.some((c) => c.chapter_no === selectedChapter)) {
        setSelectedChapter('all');
      }
    }).catch(() => setChaptersList([]));
  }, [ready, selectedClass, selectedSubject]);

  // Fetch questions when reaching Step 6 (Studio Picker)
  const loadQuestions = useCallback(() => {
    setLoadingQuestions(true);
    api.questions({
      class_level: selectedClass,
      subject: selectedSubject,
      ...(selectedChapter === 'all' ? {} : { chapter_no: selectedChapter }),
      ...(selectedType === 'all' ? {} : { item_type: selectedType }),
    }).then((qs) => {
      setQuestionsList(qs);
      setLoadingQuestions(false);
    }).catch((err) => {
      setError(err instanceof Error ? err.message : 'Failed to fetch questions');
      setLoadingQuestions(false);
    });
  }, [selectedClass, selectedSubject, selectedChapter, selectedType]);

  useEffect(() => {
    if (step >= 5) {
      loadQuestions();
    }
  }, [step, loadQuestions]);

  // Toggle adding question to paper tray
  const toggleQuestionInTray = (q: Question) => {
    setPaperTray((prev) => {
      const exists = prev.find((item) => item.question.id === q.id);
      if (exists) {
        return prev.filter((item) => item.question.id !== q.id);
      } else {
        const defaultM = q.marks || (q.item_type === 'mcq' ? 1 : q.item_type === 'short' ? 2 : 5);
        return [...prev, { question: q, marks: defaultM }];
      }
    });
  };

  const updateQuestionMarks = (qId: number, marks: number) => {
    setPaperTray((prev) =>
      prev.map((item) => (item.question.id === qId ? { ...item, marks: Math.max(1, marks) } : item))
    );
  };

  const removeQuestionFromTray = (qId: number) => {
    setPaperTray((prev) => prev.filter((item) => item.question.id !== qId));
  };

  // Tray calculations
  const trayStats = useMemo(() => {
    const mcqs = paperTray.filter((i) => i.question.item_type === 'mcq');
    const shorts = paperTray.filter((i) => i.question.item_type === 'short');
    const longs = paperTray.filter((i) => i.question.item_type === 'long');
    const totalMarks = paperTray.reduce((acc, curr) => acc + curr.marks, 0);

    return {
      totalQuestions: paperTray.length,
      mcqCount: mcqs.length,
      mcqMarks: mcqs.reduce((a, c) => a + c.marks, 0),
      shortCount: shorts.length,
      shortMarks: shorts.reduce((a, c) => a + c.marks, 0),
      longCount: longs.length,
      longMarks: longs.reduce((a, c) => a + c.marks, 0),
      totalMarks,
    };
  }, [paperTray]);

  // Filtered questions in picker view
  const visibleQuestions = useMemo(() => {
    let list = questionsList;
    if (selectedMarksFilter !== null) {
      list = list.filter((q) => q.marks === selectedMarksFilter);
    }
    if (searchQuery.trim()) {
      const qLower = searchQuery.toLowerCase();
      list = list.filter(
        (q) =>
          (q.stem_en && q.stem_en.toLowerCase().includes(qLower)) ||
          (q.stem_ur && q.stem_ur.includes(searchQuery)) ||
          q.code.toLowerCase().includes(qLower)
      );
    }
    return list;
  }, [questionsList, selectedMarksFilter, searchQuery]);

  // Action: Finalize & Generate Custom Paper
  const handleFinalizePaper = async () => {
    if (paperTray.length === 0) {
      setError('Please add at least 1 question to your paper before generating.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const currentBoard = BOARDS.find((b) => b.id === selectedBoard);
      const res = await api.customPaper({
        board: currentBoard ? currentBoard.name : 'BISE Lahore',
        class_level: selectedClass,
        subject: selectedSubject,
        title_en: `${currentBoard?.name || 'Board'} · Class ${selectedClass} ${selectedSubject} Examination`,
        school_name: schoolName,
        session_label: sessionLabel,
        watermark_text: watermarkText,
        show_answer_key: showAnswerKey,
        duration_minutes: durationMinutes,
        questions: paperTray.map((item) => ({
          question_id: item.question.id,
          marks: item.marks,
        })),
      });

      // Redirect directly to generated paper view
      window.location.href = `/paper/${res.id}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Paper generation failed');
      setBusy(false);
    }
  };

  // Action: Generate via Pattern
  const handleGenerateViaPattern = async () => {
    if (!selectedPatternCode) return;
    setBusy(true);
    setError(null);
    try {
      const paper = await api.generate({
        pattern_code: selectedPatternCode,
        school_name: schoolName,
        session_label: sessionLabel,
        watermark_text: watermarkText,
        show_answer_key: showAnswerKey,
      });
      window.location.href = `/paper/${paper.id}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Pattern generation failed');
      setBusy(false);
    }
  };

  if (!ready) return null;

  const currentBoardObj = BOARDS.find((b) => b.id === selectedBoard) || BOARDS[0];
  const currentClassObj = CLASSES.find((c) => c.level === selectedClass) || CLASSES[0];

  return (
    <main className="mx-auto max-w-7xl px-4 py-8 pb-32">
      <Nav title="Paper Generator Studio" subtitle="Simplified Exam Creator" />

      {/* Top Banner & Mode Switcher */}
      <section className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-gradient-to-r from-emerald-800 via-teal-800 to-slate-900 p-6 text-white shadow-lg">
        <div>
          <div className="flex items-center gap-2">
            <span className="rounded-full bg-emerald-500/20 px-3 py-1 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              Interactive Exam Builder
            </span>
            <span className="rounded-full bg-white/10 px-2.5 py-0.5 text-xs text-slate-200">
              Punjab & Federal Boards
            </span>
          </div>
          <h2 className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">
            Create Examination Paper
          </h2>
          <p className="mt-1 text-sm text-emerald-100/90">
            Select Board, Class, Subject & Chapter — then add questions with a single click!
          </p>
        </div>

        {/* Mode Selector */}
        <div className="flex rounded-xl bg-black/30 p-1.5 backdrop-blur-sm">
          <button
            onClick={() => setMode('studio')}
            className={`flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition ${
              mode === 'studio'
                ? 'bg-emerald-600 text-white shadow-md'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <span>⚡ Interactive Studio</span>
          </button>
          <button
            onClick={() => setMode('pattern')}
            className={`flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition ${
              mode === 'pattern'
                ? 'bg-emerald-600 text-white shadow-md'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <span>📋 Blueprint Patterns</span>
          </button>
        </div>
      </section>

      {/* Error alert */}
      {error && (
        <div className="mb-6 flex items-center justify-between rounded-xl bg-red-50 p-4 text-sm text-red-700 shadow-sm ring-1 ring-red-200">
          <span>⚠️ {error}</span>
          <button onClick={() => setError(null)} className="font-bold text-red-500 hover:text-red-700">
            ✕
          </button>
        </div>
      )}

      {/* ========================================================================= */}
      {/* MODE 1: INTERACTIVE STEP-BY-STEP STUDIO (AS REQUESTED)                    */}
      {/* ========================================================================= */}
      {mode === 'studio' && (
        <div>
          {/* Visual Step Indicator / Stepper */}
          <nav aria-label="Progress" className="mb-8 overflow-x-auto pb-2">
            <ol className="flex items-center gap-2 min-w-[700px]">
              {[
                { s: 1, label: '1. Select Board', val: currentBoardObj.name },
                { s: 2, label: '2. Select Class', val: currentClassObj.name },
                { s: 3, label: '3. Select Subject', val: selectedSubject },
                { s: 4, label: '4. Select Chapter', val: selectedChapter === 'all' ? 'All Chapters' : `Ch ${selectedChapter}` },
                { s: 5, label: '5. Type & Marks', val: selectedType.toUpperCase() },
                { s: 6, label: '6. Pick Questions', val: `${paperTray.length} added` },
              ].map((item) => (
                <li key={item.s} className="flex-1">
                  <button
                    onClick={() => setStep(item.s)}
                    className={`group flex w-full flex-col border-t-4 py-2 text-left transition ${
                      step === item.s
                        ? 'border-brand-600'
                        : step > item.s
                          ? 'border-emerald-400 hover:border-emerald-600'
                          : 'border-gray-200 hover:border-gray-300'
                    }`}
                  >
                    <span
                      className={`text-[11px] font-semibold uppercase tracking-wider ${
                        step === item.s
                          ? 'text-brand-700'
                          : step > item.s
                            ? 'text-emerald-700'
                            : 'text-gray-500'
                      }`}
                    >
                      {item.label}
                    </span>
                    <span className="truncate text-xs font-bold text-gray-800">
                      {item.val}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </nav>

          {/* ------------------------------------------------------------------- */}
          {/* STEP 1: SELECT BOARD                                                */}
          {/* ------------------------------------------------------------------- */}
          {step === 1 && (
            <section className="mb-10">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-xl font-bold text-gray-900">Step 1: Choose Examination Board</h3>
                  <p className="text-sm text-gray-600">
                    Select your educational board. Papers follow official board question formats.
                  </p>
                </div>
                <button
                  onClick={() => setStep(2)}
                  className="btn bg-brand-600 text-white hover:bg-brand-700 shadow"
                >
                  Next: Select Class ➔
                </button>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {BOARDS.map((board) => {
                  const isSelected = selectedBoard === board.id;
                  return (
                    <div
                      key={board.id}
                      onClick={() => {
                        setSelectedBoard(board.id);
                        setStep(2);
                      }}
                      className={`premium-card group relative ${
                        isSelected ? 'premium-card-active' : ''
                      }`}
                    >
                      <div className="flex items-start justify-between">
                        <span className="text-3xl">{board.icon}</span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wide uppercase ${
                            isSelected
                              ? 'bg-brand-600 text-white'
                              : 'bg-gray-100 text-gray-700 group-hover:bg-gray-200'
                          }`}
                        >
                          {board.code}
                        </span>
                      </div>

                      <h4 className="mt-3 text-base font-bold text-gray-900 group-hover:text-brand-700">
                        {board.name}
                      </h4>
                      <p className="urdu text-sm font-medium text-emerald-800">
                        {board.urduName}
                      </p>

                      <p className="mt-1 line-clamp-2 text-xs text-gray-500">
                        {board.districts}
                      </p>

                      <div className="mt-4 flex items-center justify-between border-t border-gray-100 pt-3">
                        <span className="text-[11px] font-medium text-gray-400">
                          {board.badge}
                        </span>
                        <span
                          className={`inline-flex items-center text-xs font-semibold ${
                            isSelected ? 'text-brand-700 font-bold' : 'text-gray-400 group-hover:text-gray-600'
                          }`}
                        >
                          {isSelected ? 'Selected ✓' : 'Select →'}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* ------------------------------------------------------------------- */}
          {/* STEP 2: SELECT CLASS                                                */}
          {/* ------------------------------------------------------------------- */}
          {step === 2 && (
            <section className="mb-10">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setStep(1)}
                      className="text-xs font-semibold text-brand-700 hover:underline"
                    >
                      ← Back to Boards ({currentBoardObj.name})
                    </button>
                  </div>
                  <h3 className="text-xl font-bold text-gray-900 mt-1">Step 2: Choose Class / Grade</h3>
                  <p className="text-sm text-gray-600">
                    Select matric or intermediate academic level.
                  </p>
                </div>
                <button
                  onClick={() => setStep(3)}
                  className="btn bg-brand-600 text-white hover:bg-brand-700 shadow"
                >
                  Next: Select Subject ➔
                </button>
              </div>

              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
                {CLASSES.map((cls) => {
                  const isSelected = selectedClass === cls.level;
                  return (
                    <div
                      key={cls.level}
                      onClick={() => {
                        setSelectedClass(cls.level);
                        setStep(3);
                      }}
                      className={`premium-card group ${
                        isSelected ? 'premium-card-active' : ''
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-3xl">{cls.icon}</span>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                            isSelected
                              ? 'bg-brand-600 text-white'
                              : 'bg-emerald-100 text-emerald-800'
                          }`}
                        >
                          Grade {cls.level}
                        </span>
                      </div>

                      <h4 className="mt-4 text-xl font-bold text-gray-900 group-hover:text-brand-700">
                        {cls.name}
                      </h4>
                      <p className="urdu text-base font-semibold text-emerald-800">
                        {cls.urduName}
                      </p>

                      <p className="mt-2 text-xs font-medium text-brand-800/80">
                        {cls.tag}
                      </p>
                      <p className="mt-1 text-xs text-gray-500">
                        {cls.desc}
                      </p>

                      <div className="mt-5 border-t border-gray-100 pt-3 text-right">
                        <span
                          className={`text-xs font-bold ${
                            isSelected ? 'text-brand-700' : 'text-gray-400 group-hover:text-gray-700'
                          }`}
                        >
                          {isSelected ? 'Active Selection ✓' : 'Choose Class →'}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* ------------------------------------------------------------------- */}
          {/* STEP 3: SELECT SUBJECT                                              */}
          {/* ------------------------------------------------------------------- */}
          {step === 3 && (
            <section className="mb-10">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <button
                    onClick={() => setStep(2)}
                    className="text-xs font-semibold text-brand-700 hover:underline"
                  >
                    ← Back to Class ({currentClassObj.name})
                  </button>
                  <h3 className="text-xl font-bold text-gray-900 mt-1">Step 3: Select Subject</h3>
                  <p className="text-sm text-gray-600">
                    Choose the subject for Class {selectedClass}.
                  </p>
                </div>
                <button
                  onClick={() => setStep(4)}
                  className="btn bg-brand-600 text-white hover:bg-brand-700 shadow"
                >
                  Next: Select Chapter ➔
                </button>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
                {subjectsList.map((sub) => {
                  const meta = SUBJECT_META[sub] || { urdu: sub, icon: '📚', color: 'from-slate-600 to-gray-700' };
                  const isSelected = selectedSubject === sub;
                  return (
                    <div
                      key={sub}
                      onClick={() => {
                        setSelectedSubject(sub);
                        setStep(4);
                      }}
                      className={`premium-card group ${
                        isSelected ? 'premium-card-active' : ''
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-3xl">{meta.icon}</span>
                        {isSelected && (
                          <span className="rounded-full bg-brand-600 px-2 py-0.5 text-[10px] font-bold text-white">
                            Selected ✓
                          </span>
                        )}
                      </div>

                      <h4 className="mt-3 text-lg font-bold text-gray-900 group-hover:text-brand-700">
                        {sub}
                      </h4>
                      <p className="urdu text-base font-semibold text-emerald-800">
                        {meta.urdu}
                      </p>

                      <div className="mt-4 flex items-center justify-between border-t border-gray-100 pt-3">
                        <span className="text-xs text-gray-500">PTB Curriculum</span>
                        <span className="text-xs font-semibold text-brand-700 group-hover:underline">
                          Select →
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* ------------------------------------------------------------------- */}
          {/* STEP 4: SELECT CHAPTER                                              */}
          {/* ------------------------------------------------------------------- */}
          {step === 4 && (
            <section className="mb-10">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <button
                    onClick={() => setStep(3)}
                    className="text-xs font-semibold text-brand-700 hover:underline"
                  >
                    ← Back to Subject ({selectedSubject})
                  </button>
                  <h3 className="text-xl font-bold text-gray-900 mt-1">
                    Step 4: Select Chapter(s) in {selectedSubject}
                  </h3>
                  <p className="text-sm text-gray-600">
                    Choose one chapter for chapter test, or select all for full book paper.
                  </p>
                </div>
                <button
                  onClick={() => setStep(5)}
                  className="btn bg-brand-600 text-white hover:bg-brand-700 shadow"
                >
                  Next: Question Type & Marks ➔
                </button>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {/* Option: Full Book / All Chapters */}
                <div
                  onClick={() => {
                    setSelectedChapter('all');
                    setStep(5);
                  }}
                  className={`premium-card group border-2 ${
                    selectedChapter === 'all'
                      ? 'border-brand-600 bg-brand-50/40 ring-2 ring-brand-600/30'
                      : 'border-dashed border-gray-300 hover:border-brand-400'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-2xl">📚</span>
                    <span className="badge bg-purple-100 font-bold text-purple-800">Full Book Test</span>
                  </div>
                  <h4 className="mt-2 text-base font-bold text-gray-900">
                    All Chapters / Complete Syllabus
                  </h4>
                  <p className="urdu text-sm font-semibold text-emerald-800">
                    مکمل کتاب / جامع سالانہ پرچہ
                  </p>
                  <p className="mt-1 text-xs text-gray-500">
                    Includes all {chaptersList.length} chapters in question bank
                  </p>
                </div>

                {/* Individual Chapter Cards */}
                {chaptersList.map((chap) => {
                  const isSelected = selectedChapter === chap.chapter_no;
                  return (
                    <div
                      key={chap.chapter_no}
                      onClick={() => {
                        setSelectedChapter(chap.chapter_no);
                        setStep(5);
                      }}
                      className={`premium-card group ${
                        isSelected ? 'premium-card-active' : ''
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="rounded bg-emerald-100 px-2 py-0.5 text-xs font-bold text-emerald-800">
                          Chapter {chap.chapter_no}
                        </span>
                        <span className="text-xs text-gray-500">
                          {chap.count} questions
                        </span>
                      </div>

                      <h4 className="mt-2 text-base font-bold text-gray-900 group-hover:text-brand-700">
                        {chap.chapter_title}
                      </h4>

                      <div className="mt-3 flex items-center justify-between border-t border-gray-100 pt-2 text-xs">
                        <span className="text-gray-400">Class {selectedClass}</span>
                        <span className="font-semibold text-brand-700 group-hover:underline">
                          {isSelected ? 'Selected ✓' : 'Choose Chapter →'}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* ------------------------------------------------------------------- */}
          {/* STEP 5: SELECT QUESTION TYPE & MARKS                                */}
          {/* ------------------------------------------------------------------- */}
          {step === 5 && (
            <section className="mb-10">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <button
                    onClick={() => setStep(4)}
                    className="text-xs font-semibold text-brand-700 hover:underline"
                  >
                    ← Back to Chapters
                  </button>
                  <h3 className="text-xl font-bold text-gray-900 mt-1">
                    Step 5: Question Type & Marks Filter
                  </h3>
                  <p className="text-sm text-gray-600">
                    Select question format to browse, or pick &quot;All Types&quot; to see everything.
                  </p>
                </div>
                <button
                  onClick={() => setStep(6)}
                  className="btn bg-brand-600 text-white hover:bg-brand-700 shadow"
                >
                  Go to Question Studio (Pick Questions) ➔
                </button>
              </div>

              {/* Question Type Cards */}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {TYPE_OPTIONS.map((t) => {
                  const isSelected = selectedType === t.id;
                  return (
                    <div
                      key={t.id}
                      onClick={() => {
                        setSelectedType(t.id);
                        setStep(6);
                      }}
                      className={`premium-card group ${
                        isSelected ? 'premium-card-active' : ''
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-3xl">{t.icon}</span>
                        {t.defaultMarks > 0 && (
                          <span className="rounded bg-gray-100 px-2 py-0.5 text-xs font-semibold text-gray-700">
                            {t.defaultMarks} Marks
                          </span>
                        )}
                      </div>

                      <h4 className="mt-3 text-lg font-bold text-gray-900 group-hover:text-brand-700">
                        {t.name}
                      </h4>
                      <p className="urdu text-sm font-semibold text-emerald-800">
                        {t.urduName}
                      </p>
                      <p className="mt-1 text-xs text-gray-500">
                        {t.desc}
                      </p>

                      <div className="mt-4 border-t border-gray-100 pt-3 text-right">
                        <span className="text-xs font-bold text-brand-700 group-hover:underline">
                          {isSelected ? 'Selected ✓' : 'View Questions →'}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Marks Filter Chips */}
              <div className="mt-6 rounded-xl bg-gray-50 p-4 border border-gray-200">
                <span className="text-xs font-bold uppercase tracking-wider text-gray-600 block mb-2">
                  Quick Marks Filter (Optional):
                </span>
                <div className="flex flex-wrap gap-2">
                  {[
                    { val: null, label: 'All Marks' },
                    { val: 1, label: '1 Mark (MCQs)' },
                    { val: 2, label: '2 Marks (Short)' },
                    { val: 3, label: '3 Marks (Short)' },
                    { val: 4, label: '4 Marks (Long Part)' },
                    { val: 5, label: '5 Marks (Long / Numerical)' },
                    { val: 8, label: '8 Marks (Extensive)' },
                  ].map((chip) => (
                    <button
                      key={chip.label}
                      onClick={() => {
                        setSelectedMarksFilter(chip.val);
                        setStep(6);
                      }}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                        selectedMarksFilter === chip.val
                          ? 'bg-brand-600 text-white shadow'
                          : 'bg-white text-gray-700 border border-gray-300 hover:bg-gray-100'
                      }`}
                    >
                      {chip.label}
                    </button>
                  ))}
                </div>
              </div>
            </section>
          )}

          {/* ------------------------------------------------------------------- */}
          {/* STEP 6: QUESTION PICKER & LIVE PAPER STUDIO TRAY (THE CORE FEATURE) */}
          {/* ------------------------------------------------------------------- */}
          {step === 6 && (
            <section className="mb-12">
              {/* Filter and Switcher Sub-header */}
              <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-white p-4 shadow-sm border border-gray-200">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-bold text-gray-900">Current Scope:</span>
                  <span className="badge bg-emerald-100 text-emerald-800">{currentBoardObj.name}</span>
                  <span className="badge bg-blue-100 text-blue-800">Class {selectedClass}</span>
                  <span className="badge bg-indigo-100 text-indigo-800">{selectedSubject}</span>
                  <span className="badge bg-purple-100 text-purple-800">
                    {selectedChapter === 'all' ? 'All Chapters' : `Chapter ${selectedChapter}`}
                  </span>
                  <button
                    onClick={() => setStep(4)}
                    className="text-brand-700 underline font-semibold ml-2"
                  >
                    Change Chapter ✎
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="text"
                    placeholder="Search question text or code..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs focus:border-brand-600 focus:outline-none w-56"
                  />
                  {/* Question Type Filter buttons inline */}
                  {(['all', 'mcq', 'short', 'long'] as const).map((t) => (
                    <button
                      key={t}
                      onClick={() => setSelectedType(t)}
                      className={`rounded-lg px-2.5 py-1 text-xs font-semibold uppercase ${
                        selectedType === t
                          ? 'bg-brand-600 text-white'
                          : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              </div>

              {/* Main Studio Grid: Question Bank (Left) + Paper Studio Tray (Right) */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                {/* LEFT: Question Cards Grid (8 cols on large screens) */}
                <div className="lg:col-span-8">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="text-lg font-bold text-gray-900">
                      Available Questions{' '}
                      <span className="text-sm font-normal text-gray-500">
                        ({visibleQuestions.length} in this filter)
                      </span>
                    </h3>
                    <p className="text-xs text-emerald-800 font-medium">
                      👆 Click any question card to Add / Remove it instantly
                    </p>
                  </div>

                  {loadingQuestions ? (
                    <div className="flex h-64 items-center justify-center rounded-xl bg-white border border-gray-200">
                      <div className="text-center">
                        <div className="inline-block h-8 w-8 animate-spin rounded-full border-4 border-brand-600 border-r-transparent"></div>
                        <p className="mt-2 text-sm text-gray-500">Loading questions from bank...</p>
                      </div>
                    </div>
                  ) : visibleQuestions.length === 0 ? (
                    <div className="rounded-xl bg-white p-12 text-center border border-gray-200">
                      <p className="text-base font-semibold text-gray-700">No questions found</p>
                      <p className="mt-1 text-sm text-gray-500">
                        Try changing the question type filter or searching another term.
                      </p>
                      <button
                        onClick={() => {
                          setSelectedType('all');
                          setSelectedMarksFilter(null);
                          setSearchQuery('');
                        }}
                        className="btn-ghost mt-4 text-xs"
                      >
                        Reset Filters
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-3.5">
                      {visibleQuestions.map((q) => {
                        const inTrayItem = paperTray.find((item) => item.question.id === q.id);
                        const isInTray = !!inTrayItem;
                        const currentMarks = inTrayItem ? inTrayItem.marks : q.marks || (q.item_type === 'mcq' ? 1 : q.item_type === 'short' ? 2 : 5);

                        return (
                          <div
                            key={q.id}
                            onClick={() => toggleQuestionInTray(q)}
                            className={`relative cursor-pointer rounded-xl border-2 p-4 transition-all duration-150 ${
                              isInTray
                                ? 'border-emerald-600 bg-emerald-50/50 shadow-md ring-2 ring-emerald-600/20'
                                : 'border-gray-200 bg-white hover:border-gray-300 hover:shadow-sm'
                            }`}
                          >
                            {/* Card Top Row */}
                            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-100 pb-2.5">
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-xs font-bold text-gray-800">
                                  {q.code}
                                </span>
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
                                    q.item_type === 'mcq'
                                      ? 'bg-indigo-100 text-indigo-800'
                                      : q.item_type === 'short'
                                        ? 'bg-teal-100 text-teal-800'
                                        : 'bg-purple-100 text-purple-800'
                                  }`}
                                >
                                  {q.item_type.toUpperCase()}
                                </span>
                                <span className="rounded bg-gray-100 px-2 py-0.5 text-[11px] text-gray-600">
                                  Ch {q.chapter_no}
                                </span>
                              </div>

                              <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                                {/* Marks pill / modifier */}
                                <div className="flex items-center gap-1 bg-amber-50 rounded-lg px-2 py-0.5 border border-amber-200">
                                  <span className="text-[11px] font-semibold text-amber-800">Marks:</span>
                                  {isInTray ? (
                                    <input
                                      type="number"
                                      min={1}
                                      max={25}
                                      value={currentMarks}
                                      onChange={(e) => updateQuestionMarks(q.id, Number(e.target.value))}
                                      className="w-10 rounded border border-amber-300 bg-white px-1 py-0 text-center text-xs font-bold text-gray-900"
                                      title="Change marks for this question"
                                    />
                                  ) : (
                                    <span className="text-xs font-bold text-amber-900">{currentMarks}</span>
                                  )}
                                </div>

                                {/* Single Click Button */}
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    toggleQuestionInTray(q);
                                  }}
                                  className={`rounded-lg px-3 py-1 text-xs font-bold transition shadow-sm ${
                                    isInTray
                                      ? 'bg-emerald-600 text-white hover:bg-emerald-700'
                                      : 'bg-brand-600 text-white hover:bg-brand-700'
                                  }`}
                                >
                                  {isInTray ? '✓ In Paper' : '+ Add Question'}
                                </button>
                              </div>
                            </div>

                            {/* Stems: English + Urdu */}
                            <div className="mt-3 space-y-2">
                              {q.stem_en && (
                                <p className="text-sm font-medium text-gray-900 leading-relaxed">
                                  {clean(q.stem_en)}
                                </p>
                              )}
                              {q.stem_ur && (
                                <p className="urdu text-base font-medium text-gray-900">
                                  {clean(q.stem_ur)}
                                </p>
                              )}
                            </div>

                            {/* Options preview for MCQs */}
                            {q.options && q.options.length > 0 && (
                              <div className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2 pt-2 border-t border-gray-100">
                                {q.options.map((opt, idx) => (
                                  <div
                                    key={idx}
                                    className={`flex items-start gap-2 rounded-md p-1.5 text-xs ${
                                      opt.is_correct
                                        ? 'bg-emerald-50 text-emerald-900 font-semibold'
                                        : 'bg-gray-50 text-gray-700'
                                    }`}
                                  >
                                    <span className="font-bold uppercase text-gray-500">
                                      {opt.label || String.fromCharCode(65 + idx)}.
                                    </span>
                                    <span className={isUrdu(opt.text) ? 'urdu text-sm' : ''}>
                                      {clean(opt.text)}
                                    </span>
                                    {opt.is_correct && (
                                      <span className="ml-auto text-emerald-700 font-bold">✓</span>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* RIGHT: Live Paper Studio Tray & Controls (4 cols on large screens) */}
                <div className="lg:col-span-4">
                  <div className="sticky top-6 space-y-4">
                    {/* Paper Summary Card */}
                    <div className="rounded-2xl bg-white p-5 shadow-md border border-gray-200">
                      <div className="flex items-center justify-between border-b border-gray-100 pb-3">
                        <h4 className="text-base font-bold text-gray-900">
                          Current Paper Blueprint
                        </h4>
                        <span className="badge bg-emerald-100 font-bold text-emerald-800">
                          {trayStats.totalQuestions} Selected
                        </span>
                      </div>

                      {/* Marks & Question breakdown */}
                      <div className="mt-4 grid grid-cols-2 gap-3 text-center">
                        <div className="rounded-xl bg-emerald-50 p-3 border border-emerald-100">
                          <p className="text-xs font-semibold text-emerald-700">Total Marks</p>
                          <p className="mt-0.5 text-2xl font-black text-emerald-900">
                            {trayStats.totalMarks}
                          </p>
                        </div>
                        <div className="rounded-xl bg-brand-50 p-3 border border-brand-100">
                          <p className="text-xs font-semibold text-brand-700">Questions</p>
                          <p className="mt-0.5 text-2xl font-black text-brand-900">
                            {trayStats.totalQuestions}
                          </p>
                        </div>
                      </div>

                      <div className="mt-3 space-y-1.5 text-xs text-gray-600 border-t border-gray-100 pt-3">
                        <div className="flex justify-between">
                          <span>Section A (MCQs):</span>
                          <span className="font-semibold text-gray-900">
                            {trayStats.mcqCount} items · {trayStats.mcqMarks} marks
                          </span>
                        </div>
                        <div className="flex justify-between">
                          <span>Section B (Short):</span>
                          <span className="font-semibold text-gray-900">
                            {trayStats.shortCount} items · {trayStats.shortMarks} marks
                          </span>
                        </div>
                        <div className="flex justify-between">
                          <span>Section C (Long):</span>
                          <span className="font-semibold text-gray-900">
                            {trayStats.longCount} items · {trayStats.longMarks} marks
                          </span>
                        </div>
                      </div>

                      {/* Paper Header Settings */}
                      <div className="mt-4 space-y-2.5 border-t border-gray-100 pt-3">
                        <div>
                          <label className="label text-[10px]">School / Academy Name</label>
                          <input
                            type="text"
                            value={schoolName}
                            onChange={(e) => setSchoolName(e.target.value)}
                            className="input text-xs py-1.5"
                          />
                        </div>
                        <div>
                          <label className="label text-[10px]">Examination Title</label>
                          <input
                            type="text"
                            value={sessionLabel}
                            onChange={(e) => setSessionLabel(e.target.value)}
                            className="input text-xs py-1.5"
                          />
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          <div>
                            <label className="label text-[10px]">Time (Minutes)</label>
                            <input
                              type="number"
                              min={15}
                              max={240}
                              value={durationMinutes}
                              onChange={(e) => setDurationMinutes(Number(e.target.value))}
                              className="input text-xs py-1.5"
                            />
                          </div>
                          <div>
                            <label className="label text-[10px]">Watermark</label>
                            <input
                              type="text"
                              value={watermarkText}
                              onChange={(e) => setWatermarkText(e.target.value)}
                              className="input text-xs py-1.5"
                            />
                          </div>
                        </div>
                        <div className="flex items-center gap-2 pt-1">
                          <input
                            type="checkbox"
                            id="answerKeyCheck"
                            checked={showAnswerKey}
                            onChange={(e) => setShowAnswerKey(e.target.checked)}
                            className="h-4 w-4 rounded text-brand-600"
                          />
                          <label htmlFor="answerKeyCheck" className="text-xs text-gray-700 cursor-pointer">
                            Include Answer Key in printout
                          </label>
                        </div>
                      </div>

                      {/* Primary Actions */}
                      <div className="mt-5 space-y-2">
                        <button
                          type="button"
                          disabled={busy || paperTray.length === 0}
                          onClick={handleFinalizePaper}
                          className="w-full btn bg-emerald-600 text-white hover:bg-emerald-700 shadow-md py-3 text-sm font-bold disabled:opacity-50"
                        >
                          {busy ? 'Generating Paper...' : '🚀 Generate & Print Paper'}
                        </button>

                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={paperTray.length === 0}
                            onClick={() => setShowTrayDrawer(true)}
                            className="btn-ghost flex-1 text-xs"
                          >
                            View Items ({paperTray.length})
                          </button>
                          <button
                            type="button"
                            disabled={paperTray.length === 0}
                            onClick={() => setPaperTray([])}
                            className="btn-ghost text-xs text-red-600 hover:text-red-700"
                            title="Clear all selected questions"
                          >
                            Clear
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          )}

          {/* Drawer / Modal to view and reorder all selected items */}
          {showTrayDrawer && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
              <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
                <div className="flex items-center justify-between border-b border-gray-100 pb-3">
                  <div>
                    <h3 className="text-lg font-bold text-gray-900">
                      Selected Questions ({paperTray.length})
                    </h3>
                    <p className="text-xs text-gray-500">
                      Total Marks: {trayStats.totalMarks} · {currentBoardObj.name} · Class {selectedClass}
                    </p>
                  </div>
                  <button
                    onClick={() => setShowTrayDrawer(false)}
                    className="rounded-lg p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
                  >
                    ✕
                  </button>
                </div>

                <div className="mt-4 space-y-3">
                  {paperTray.map((item, idx) => (
                    <div
                      key={item.question.id}
                      className="flex items-start justify-between gap-3 rounded-lg border border-gray-200 p-3 text-xs"
                    >
                      <div className="flex-1">
                        <div className="flex items-center gap-2 font-mono font-bold text-gray-800">
                          <span>#{idx + 1}</span>
                          <span>{item.question.code}</span>
                          <span className="uppercase text-brand-700">[{item.question.item_type}]</span>
                          <span className="text-gray-500 font-normal">Ch {item.question.chapter_no}</span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-gray-900">
                          {clean(item.question.stem_en || item.question.stem_ur || '')}
                        </p>
                      </div>

                      <div className="flex items-center gap-2">
                        <div className="flex items-center gap-1">
                          <span className="text-gray-500 font-medium">Marks:</span>
                          <input
                            type="number"
                            min={1}
                            max={25}
                            value={item.marks}
                            onChange={(e) => updateQuestionMarks(item.question.id, Number(e.target.value))}
                            className="w-12 rounded border border-gray-300 p-1 text-center font-bold text-gray-900"
                          />
                        </div>
                        <button
                          onClick={() => removeQuestionFromTray(item.question.id)}
                          className="rounded p-1 text-red-500 hover:bg-red-50 hover:text-red-700"
                          title="Remove from paper"
                        >
                          ✕
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="mt-6 flex justify-end gap-2 border-t border-gray-100 pt-4">
                  <button
                    onClick={() => setShowTrayDrawer(false)}
                    className="btn-ghost text-xs"
                  >
                    Close
                  </button>
                  <button
                    onClick={() => {
                      setShowTrayDrawer(false);
                      handleFinalizePaper();
                    }}
                    disabled={busy || paperTray.length === 0}
                    className="btn bg-emerald-600 text-white hover:bg-emerald-700 text-xs font-bold"
                  >
                    Proceed to Generate ➔
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ========================================================================= */}
      {/* MODE 2: BLUEPRINT PATTERN GENERATOR (CLASSIC PRESET SCHEMES)              */}
      {/* ========================================================================= */}
      {mode === 'pattern' && (
        <section className="rounded-2xl bg-white p-6 shadow-sm border border-gray-200">
          <div className="mb-4">
            <h3 className="text-lg font-bold text-gray-900">Official Board Schemes</h3>
            <p className="text-sm text-gray-600">
              Select an official blueprint pattern to automatically generate balanced examination papers according to board specification tables.
            </p>
          </div>

          <div className="space-y-3">
            {patterns.map((p) => {
              const isSelected = selectedPatternCode === p.code;
              return (
                <div
                  key={p.code}
                  onClick={() => setSelectedPatternCode(p.code)}
                  className={`cursor-pointer rounded-xl border-2 p-4 transition ${
                    isSelected
                      ? 'border-emerald-600 bg-emerald-50/40 ring-2 ring-emerald-600/20'
                      : 'border-gray-200 bg-white hover:border-gray-300'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-3">
                      <span
                        className={`h-4 w-4 rounded-full border-2 ${
                          isSelected ? 'border-emerald-600 bg-emerald-600' : 'border-gray-400'
                        }`}
                      />
                      <span className="font-bold text-gray-900">{p.name}</span>
                      {p.is_default && (
                        <span className="rounded bg-gray-800 px-1.5 py-0.5 text-[10px] font-bold uppercase text-white">
                          default
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span className="text-gray-600">
                        Theory {p.total_marks} Marks · {p.duration_minutes} Mins
                      </span>
                      <span className="badge bg-emerald-100 text-emerald-800">
                        {p.scheme_status}
                      </span>
                    </div>
                  </div>

                  <p className="mt-2 text-xs text-gray-600">
                    {p.board} · Class {p.class_level} · Basis: {p.document_name || 'Board Scheme'}
                  </p>
                </div>
              );
            })}
          </div>

          <div className="mt-6 flex justify-end">
            <button
              onClick={handleGenerateViaPattern}
              disabled={busy || !selectedPatternCode}
              className="btn bg-brand-600 text-white hover:bg-brand-700 shadow"
            >
              {busy ? 'Generating Paper...' : 'Generate from Selected Pattern ➔'}
            </button>
          </div>
        </section>
      )}

      {/* ========================================================================= */}
      {/* RECENT PAPERS TABLE                                                       */}
      {/* ========================================================================= */}
      {recentPapers.length > 0 && (
        <section className="mt-12 rounded-2xl bg-white p-6 shadow-sm border border-gray-200">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-lg font-bold text-gray-900">Your Generated Papers</h3>
              <p className="text-xs text-gray-500">
                View, download PDF/DOCX, or print papers created for your school.
              </p>
            </div>
            <span className="badge bg-gray-100 text-gray-700">{recentPapers.length} Papers</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-gray-50 uppercase tracking-wider text-gray-500">
                <tr>
                  <th className="p-3">Paper Code</th>
                  <th className="p-3">Title & Subject</th>
                  <th className="p-3">Class</th>
                  <th className="p-3">Marks</th>
                  <th className="p-3">Created</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {recentPapers.slice(0, 10).map((paper) => (
                  <tr key={paper.id} className="hover:bg-gray-50/80 transition">
                    <td className="p-3 font-mono font-bold text-gray-900">
                      {paper.code}
                      {paper.variant_code && (
                        <span className="ml-1 rounded bg-amber-100 px-1 py-0.5 text-[10px] text-amber-800">
                          Var {paper.variant_code}
                        </span>
                      )}
                    </td>
                    <td className="p-3 font-medium text-gray-800">
                      {paper.title_en}
                    </td>
                    <td className="p-3">Class {paper.class_level}</td>
                    <td className="p-3 font-bold text-emerald-800">{paper.total_marks}</td>
                    <td className="p-3 text-gray-500">
                      {new Date(paper.created_at).toLocaleDateString()}
                    </td>
                    <td className="p-3 text-right space-x-2">
                      <Link
                        href={`/paper/${paper.id}`}
                        className="rounded px-2.5 py-1 font-semibold text-brand-700 bg-brand-50 hover:bg-brand-100"
                      >
                        Preview / Print ↗
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
}
