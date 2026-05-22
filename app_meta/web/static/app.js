// ── State ─────────────────────────────────────────────────────────────────────
let currentSessionId = null;
let browseSessionId = null;
let currentBrowsePage = 1;
let browseSearchTimeout = null;

let testSessionId = null;
let testCount = 10;
let testQuestions = [];
let testAnswers = {};
let currentTestIndex = 0;
let allHistory = [];

// ── Tab switching ─────────────────────────────────────────────────────────────
function switchTab(name) {
  if (name !== 'test') {
    const testInProgress = testSessionId &&
      !document.getElementById('test-question-section').classList.contains('hidden');
    if (testInProgress) {
      const confirmed = confirm('You are in the middle of a test. Switching tabs will end your current test session. Continue?');
      if (!confirmed) return;
      resetTest();
    }
  }

  const wrapper = document.getElementById('test-history-wrapper');
  if (wrapper) {
    wrapper.style.display = name === 'test' ? 'block' : 'none';
    if (name !== 'test') {
      document.getElementById('test-history-panel').classList.add('hidden');
      document.getElementById('test-history-btn').textContent = 'Past Tests';
    }
  }

  if (name === 'ask') {
    document.getElementById('ask-center-wrapper').classList.remove('has-answer');
    ['answer-section','keywords-section','sources-section','graph-section','explain-row']
      .forEach(id => document.getElementById(id).classList.add('hidden'));
    currentSessionId = null;
    document.querySelectorAll('.history-item').forEach(el => el.classList.remove('active-history'));
  }

  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.sidebar-tab').forEach(b => b.classList.remove('active'));
  document.getElementById(`tab-${name}`).classList.add('active');
  document.getElementById(`nav-${name}`).classList.add('active');

  if (name === 'browse' && document.getElementById('browse-results').innerHTML === '') {
    loadBrowse(1);
  }
}

// ── Shared utilities ──────────────────────────────────────────────────────────
function parseQuestion(raw) {
  const lines = raw.trim().split('\n').map(l => l.trim()).filter(l => l);
  const options = {};
  const questionLines = [];
  for (const line of lines) {
    const match = line.match(/^([A-E])[.)]\s*(.+)$/) || 
              line.match(/^"([A-E])"\s*:\s*"(.+)"[,]?$/);
    if (match) options[match[1]] = match[2];
    else questionLines.push(line);
  }
  return { question: questionLines.join(' ').trim(), options };
}

function renderSources(sources, containerId) {
  const container = document.getElementById(containerId);
  container.innerHTML = '';
  sources.forEach(s => {
    container.innerHTML += `
      <div class="source-item">
        <div class="source-score">${s.score.toFixed(4)}</div>
        <div class="source-info">
          <div class="book">${s.book || 'Unknown'}</div>
          <div class="section">${s.section || ''} ${s.node_id ? '· node: ' + s.node_id : ''}</div>
        </div>
      </div>`;
  });
}

async function renderGraph(data, containerId, labelId, sectionId) {
  console.log("MERMAID:", data.mermaid);
  const container = document.getElementById(containerId);
  container.innerHTML = '';

  const mermaidDiv = document.createElement('div');
  mermaidDiv.className = 'mermaid';
  mermaidDiv.textContent = data.mermaid;
  container.appendChild(mermaidDiv);

  document.getElementById(sectionId).classList.remove('hidden');

  try {
    await mermaid.run({ nodes: [mermaidDiv] });
    const svg = mermaidDiv.querySelector('svg');
    if (svg) {
      svg.setAttribute('width', '100%');
      svg.setAttribute('height', '100%');
      svg.style.width = '100%';
      svg.style.height = '100%';
      svgPanZoom(svg, {
        zoomEnabled: true, controlIconsEnabled: true,
        fit: true, center: true, minZoom: 0.3, maxZoom: 5
      });
    }
  } catch(e) {
    console.error('Mermaid error:', e);
    container.innerHTML = `<pre style="padding:1rem;color:#333;font-size:0.8rem;">${data.mermaid}</pre>`;
  }

  document.getElementById(labelId).textContent =
    data.from_internal_knowledge ? 'REASONING GRAPH — INTERNAL KNOWLEDGE' : 'REASONING GRAPH — MERMAID';
  document.getElementById(sectionId).scrollIntoView({ behavior: 'smooth' });
}

async function fetchExplain(sessionId) {
  const res = await fetch('/explain', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId })
  });
  if (!res.ok) throw new Error(`Server error: ${res.status}`);
  return await res.json();
}

// ══════════════════════════════════════════════════════════════ ASK TAB

async function submitQuestion() {
  const raw = document.getElementById('input-text').value.trim();
  if (!raw) return;

  document.getElementById('error-msg').textContent = '';
  const parsed = parseQuestion(raw);

  const btn = document.getElementById('ask-btn');
  const spinner = document.getElementById('ask-spinner');
  btn.disabled = true;
  spinner.style.display = 'block';
  document.getElementById('ask-label').textContent = 'Thinking...';

  ['answer-section','keywords-section','sources-section','graph-section','explain-row']
    .forEach(id => document.getElementById(id).classList.add('hidden'));

  try {
    const res = await fetch('/ask', {
      method: 'POST',
      headers: { 
        'Content-Type': 'application/json',
        ...authHeaders()
      },
      body: JSON.stringify(parsed)
    });
    if (!res.ok) throw new Error(`Server error: ${res.status}`);
    const data = await res.json();
    currentSessionId = data.session_id;
    console.log("Session ID set:", currentSessionId);
    renderAskAnswer(data);
    loadAskHistory(); 
  } catch(e) {
    document.getElementById('error-msg').textContent = `Error: ${e.message}`;
  } finally {
    btn.disabled = false;
    spinner.style.display = 'none';
    document.getElementById('ask-label').textContent = 'Ask';
  }
}

function renderAskAnswer(data) {
  // Reset explain button properly
  const explainBtn = document.getElementById('explain-btn');
  explainBtn.onclick = () => explainAnswer();
  explainBtn.disabled = false;
  // Don't use textContent — it wipes the spinner child element

  // Stop vertical centering
  document.getElementById('ask-center-wrapper').classList.add('has-answer');

  const answerTextEl = document.getElementById('answer-text');
  if (data.has_options && data.answer && data.answer.length === 1) {
    answerTextEl.className = 'answer-text';
    document.getElementById('answer-letter').textContent = data.answer;
  } else {
    answerTextEl.className = 'answer-text general';
    document.getElementById('answer-letter').textContent = '';
  }
  answerTextEl.textContent = data.answer_raw;

  document.getElementById('meta-context').textContent = data.context_used ? 'YES' : 'NO';
  document.getElementById('meta-score').textContent = data.best_score.toFixed(4);

  const kwContainer = document.getElementById('keywords-container');
  kwContainer.innerHTML = '';
  if (data.keywords) {
    data.keywords.split(',').map(k => k.trim()).filter(k => k).forEach(kw => {
      const tag = document.createElement('span');
      tag.className = 'keyword-tag';
      tag.textContent = kw;
      kwContainer.appendChild(tag);
    });
  }

  renderSources(data.sources, 'sources-container');

  ['answer-section','keywords-section','sources-section']
    .forEach(id => document.getElementById(id).classList.remove('hidden'));
  document.getElementById('explain-row').classList.remove('hidden');
}

async function explainAnswer() {
  if (!currentSessionId) {
    console.log("No session ID — cannot explain");
    return;
  }
  console.log('=== /explain request session_id ===', currentSessionId);
  const btn = document.getElementById('explain-btn');
  const spinner = document.getElementById('explain-spinner');
  if (!btn || !spinner) return;
  btn.disabled = true;
  spinner.style.display = 'block';
  try {
    const data = await fetchExplain(currentSessionId);
    console.log('=== /explain response ===', data); 
    await renderGraph(data, 'graph-container-inner', 'graph-label', 'graph-section');
  } catch(e) {
    document.getElementById('error-msg').textContent = `Explain error: ${e.message}`;
  } finally {
    btn.disabled = false;
    spinner.style.display = 'none';
  }
}

async function loadAskHistory() {
  if (!authToken) return;
  try {
    const res = await fetch('/history/ask', { headers: authHeaders() });
    const data = await res.json();
    allHistory = data.history || [];  // ← assign to allHistory
    renderAskHistory(allHistory);
  } catch(e) {
    console.error('Failed to load history:', e);
  }
}

function filterHistory() {
  const query = document.getElementById('history-search').value.toLowerCase().trim();
  if (!query) {
    renderAskHistory(allHistory);
    return;
  }
  const filtered = allHistory.filter(h =>
    (h.question_full || h.question).toLowerCase().includes(query)
  );
  renderAskHistory(filtered);
}

// ══════════════════════════════════════════════════════════════ BROWSE TAB

function debouncedSearch() {
  clearTimeout(browseSearchTimeout);
  browseSearchTimeout = setTimeout(() => loadBrowse(1), 400);
}

function browseShowAnswer(btn, answerIdx, options) {
  const card = btn.closest('.question-card');
  const answerDiv = card.querySelector('.browse-correct-answer');
  
  if (answerDiv.classList.contains('hidden')) {
    answerDiv.textContent = `Correct Answer: ${answerIdx}. ${options[answerIdx]}`;
    answerDiv.classList.remove('hidden');
    btn.textContent = 'Hide Answer';
  } else {
    answerDiv.classList.add('hidden');
    btn.textContent = 'Show Answer';
  }
}

function closeCard(btn) {
  const card = btn.closest('.question-card');
  card.classList.remove('expanded');
  card.querySelector('.q-preview').style.display = 'block';
}

async function loadBrowse(page) {

  if (browseAbortController) {
    browseAbortController.abort();
    browseAbortController = null;
  }

  currentBrowsePage = page;
  const search = document.getElementById('browse-search').value.trim();
  const resultsEl = document.getElementById('browse-results');
  const paginationEl = document.getElementById('browse-pagination');

  resultsEl.innerHTML = '<div style="color:var(--text-muted);font-family:DM Mono,monospace;font-size:0.8rem;padding:1rem;">Loading...</div>';

  try {
    const params = new URLSearchParams({ page, per_page: 7 });
    if (search) params.set('search', search);
    const res = await fetch(`/questions?${params}`);
    const data = await res.json();

    resultsEl.innerHTML = '';
    if (data.questions.length === 0) {
      resultsEl.innerHTML = '<div style="color:var(--text-muted);font-family:DM Mono,monospace;font-size:0.8rem;padding:1rem;">No questions found.</div>';
      paginationEl.innerHTML = '';
      return;
    }

    data.questions.forEach(q => {
      const card = document.createElement('div');
      card.className = 'question-card';

      // Safely encode question data
      const qData = JSON.stringify(q);

     card.innerHTML = `
      <div class="q-preview"><span style="font-family:'DM Mono',monospace;color:var(--accent);font-size:0.75rem;margin-right:0.5rem;">#${q.id + 1}</span>${q.preview}</div>
      <div class="q-full">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.75rem;">
          <span style="font-family:'DM Mono',monospace;color:var(--accent);font-size:0.8rem;">#${q.id + 1}</span>
          <button class="btn btn-secondary btn-sm" onclick="closeCard(this)">✕ Close</button>
        </div>
        <div style="font-size:0.85rem;line-height:1.6;margin-bottom:1rem;">${q.question}</div>
        <ul class="options-list">
          ${Object.entries(q.options).map(([k, v]) =>
            `<li style="cursor:default;"><strong>${k}.</strong> ${v}</li>`
          ).join('')}
        </ul>
        <div style="display:flex;gap:0.75rem;margin-top:0.75rem;flex-wrap:wrap;">
          <button class="btn btn-secondary btn-sm" 
            onclick="browseShowAnswer(this, '${q.answer_idx}', ${JSON.stringify(q.options).replace(/"/g, '&quot;')})">
            Show Answer
          </button>
          <button class="btn btn-primary btn-sm" onclick="browseAskQuestion(this)">
            Explain
          </button>
        </div>
        <div class="browse-correct-answer hidden" style="margin-top:0.75rem;font-family:'DM Mono',monospace;font-size:0.85rem;color:var(--accent);"></div>
        <div class="browse-inline-answer hidden" style="margin-top:1rem;"></div>
        <div class="browse-inline-explain hidden" style="margin-top:0.75rem;">
          <button class="btn btn-secondary btn-sm" onclick="browseInlineExplain(this)">
            Show Reasoning Graph
          </button>
        </div>
        <div class="browse-inline-graph hidden" style="margin-top:1rem;">
          <div class="card-label">Reasoning Graph — Mermaid</div>
          <div class="graph-container" style="height:450px;">
            <div class="browse-graph-inner" style="width:100%;height:100%;"></div>
          </div>
        </div>
      </div>`;
      // Store question data on the card element
      card._questionData = q;

      // Click preview to expand
      card.querySelector('.q-preview').addEventListener('click', () => {
        const isExpanded = card.classList.contains('expanded');
        // Close all other cards first
        document.querySelectorAll('.question-card.expanded').forEach(c => {
          if (c !== card) {
            c.classList.remove('expanded');
            c.querySelector('.q-preview').style.display = 'block';
          }
        });
        card.classList.toggle('expanded');
        card.querySelector('.q-preview').style.display = 
          card.classList.contains('expanded') ? 'none' : 'block';
      });

      resultsEl.appendChild(card);
    });

    // Pagination
    paginationEl.innerHTML = '';
    const totalPages = data.total_pages;
    let prevWasEllipsis = false;

    for (let i = 1; i <= totalPages; i++) {
      const nearCurrent = Math.abs(i - page) <= 2;
      const isEdge = i <= 2 || i >= totalPages - 1;

      if (nearCurrent || isEdge) {
        prevWasEllipsis = false;
        const pageNum = i;
        const btn = document.createElement('button');
        btn.className = `page-btn ${pageNum === page ? 'active' : ''}`;
        btn.textContent = pageNum;
        btn.addEventListener('click', function() { loadBrowse(pageNum); });
        paginationEl.appendChild(btn);
      } else if (!prevWasEllipsis) {
        prevWasEllipsis = true;
        const ellipsis = document.createElement('span');
        ellipsis.style.cssText = 'color:var(--text-muted);padding:0 0.5rem;';
        ellipsis.textContent = '...';
        paginationEl.appendChild(ellipsis);
      }
    }

  } catch(e) {
    resultsEl.innerHTML = `<div style="color:#ff6b6b;padding:1rem;">Error: ${e.message}</div>`;
  }
}

let browseAbortController = null;

async function browseAskQuestion(btn) {
  const card = btn.closest('.question-card');
  const q = card._questionData;
  const answerDiv = card.querySelector('.browse-inline-answer');
  const explainDiv = card.querySelector('.browse-inline-explain');

  // Cancel any previous pending request
  if (browseAbortController) {
    browseAbortController.abort();
  }
  browseAbortController = new AbortController();

  btn.disabled = true;
  btn.textContent = 'Thinking...';
  answerDiv.classList.add('hidden');
  explainDiv.classList.add('hidden');

  try {
    const res = await fetch('/ask', {
      method: 'POST',
      headers: { 
        'Content-Type': 'application/json',
        ...authHeaders()
      },
      body: JSON.stringify({ question: q.question, options: q.options }),
      signal: browseAbortController.signal  // attach abort signal
    });
    const data = await res.json();
    card._sessionId = data.session_id;

    answerDiv.innerHTML = `
      <div style="background:var(--surface2);border-radius:8px;padding:1rem;border-left:3px solid var(--accent);">
        <div style="font-family:'DM Serif Display',serif;font-size:2rem;color:var(--accent);">${data.answer || '→'}</div>
        <div style="font-size:0.8rem;color:var(--text-muted);margin-top:0.25rem;font-family:'DM Mono',monospace;">
          context: ${data.context_used ? 'YES' : 'NO'} · score: ${data.best_score.toFixed(4)}
        </div>
        <div style="font-size:0.8rem;color:var(--text);margin-top:0.5rem;">${data.answer_raw.slice(0, 300)}</div>
      </div>`;
    answerDiv.classList.remove('hidden');
    explainDiv.classList.remove('hidden');
    btn.textContent = 'Explain';
    btn.disabled = false;
  } catch(e) {
    if (e.name === 'AbortError') {
      btn.textContent = 'Explain';
      btn.disabled = false;
      return;
    }
    btn.textContent = 'Error';
    btn.disabled = false;
  }
}

async function browseInlineExplain(btn) {
  const card = btn.closest('.question-card');
  const sessionId = card._sessionId;
  if (!sessionId) return;

  const graphDiv = card.querySelector('.browse-inline-graph');
  const graphInner = card.querySelector('.browse-graph-inner');

  btn.disabled = true;
  btn.textContent = 'Loading...';

  try {
    const data = await fetchExplain(sessionId);
    
    graphDiv.classList.remove('hidden');
    graphDiv.style.height = '450px';
    graphInner.style.width = '100%';
    graphInner.style.height = '450px';
    graphInner.innerHTML = '';

    const mermaidDiv = document.createElement('div');
    mermaidDiv.className = 'mermaid';
    mermaidDiv.style.width = '100%';
    mermaidDiv.style.height = '100%';
    mermaidDiv.textContent = data.mermaid;
    graphInner.appendChild(mermaidDiv);

    await mermaid.run({ nodes: [mermaidDiv] });
    const svg = mermaidDiv.querySelector('svg');
    if (svg) {
      svg.setAttribute('width', '100%');
      svg.setAttribute('height', '100%');
      svg.style.width = '100%';
      svg.style.height = '100%';
      setTimeout(() => {
        svgPanZoom(svg, {
          zoomEnabled: true, controlIconsEnabled: true,
          fit: true, center: true, minZoom: 0.2, maxZoom: 5
        });
      }, 150);
    }
    btn.textContent = 'Graph shown';
  } catch(e) {
    btn.textContent = 'Error';
    console.error(e);
  }
}

// ══════════════════════════════════════════════════════════════ TEST TAB

function selectCount(btn, count) {
  document.querySelectorAll('.count-btn').forEach(b => b.classList.remove('selected'));
  btn.classList.add('selected');
  testCount = count;
}

async function startTest() {
  const spinner = document.getElementById('test-start-spinner');
  spinner.style.display = 'block';

  try {
    const res = await fetch('/test/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ count: testCount })
    });
    const data = await res.json();
    console.log("Test started:", data);
    testSessionId = data.test_session_id;
    testQuestions = data.questions;
    testAnswers = {};
    currentTestIndex = 0;

    document.getElementById('test-setup-section').classList.add('hidden');
    document.getElementById('test-results-section').classList.add('hidden');
    document.getElementById('test-question-section').classList.remove('hidden');

    renderTestQuestion(0);
  } catch(e) {
    document.getElementById('test-error').textContent = `Error: ${e.message}`;
  } finally {
    spinner.style.display = 'none';
  }
}

function renderTestQuestion(index) {
  currentTestIndex = index;
  const q = testQuestions[index];

  document.getElementById('test-progress').textContent =
    `Question ${index + 1} of ${testQuestions.length}`;
  document.getElementById('test-progress-fill').style.width =
    `${(index / testQuestions.length) * 100}%`;
  document.getElementById('test-question-text').textContent = q.question;

  const optsList = document.getElementById('test-options-list');
  optsList.dataset.pending = testAnswers[q.id] || '';
  optsList.innerHTML = '';
  const isSubmitted = testAnswers[q.id] !== undefined;

  Object.entries(q.options).forEach(([k, v]) => {
    const li = document.createElement('li');
    li.innerHTML = `<strong>${k}.</strong> ${v}`;
    li.onclick = () => selectTestAnswer(k, li);
    if (testAnswers[q.id] === k) li.classList.add('selected');
    optsList.appendChild(li);
  });
  // Submit row
  const submitBtn = document.getElementById('test-submit-q-btn');
  const submittedLabel = document.getElementById('test-submitted-answer');
  submitBtn.style.display = 'inline-flex';
  if (isSubmitted) {
    submitBtn.textContent = 'Update Answer';
    submittedLabel.style.display = 'inline';
    submittedLabel.textContent = `Current answer: ${testAnswers[q.id]}`;
  } else {
    submitBtn.textContent = 'Submit Answer';
    submittedLabel.style.display = 'none';
  }
  // Nav
  document.getElementById('test-prev-btn').disabled = index === 0;
  document.getElementById('test-next-btn').disabled = index === testQuestions.length - 1;

  // Answered count
  const answeredCount = Object.keys(testAnswers).length;
  document.getElementById('test-answered-count').textContent =
    `${answeredCount} / ${testQuestions.length} answered`;
}

function selectTestAnswer(answer, liEl) {
  // Store pending selection (not yet submitted)
  document.querySelectorAll('.test-options li').forEach(li => li.classList.remove('selected'));
  liEl.classList.add('selected');
  liEl.dataset.pending = answer;

  // Store on the list for submitCurrentAnswer to read
  document.getElementById('test-options-list').dataset.pending = answer;
}

function submitCurrentAnswer() {
  const q = testQuestions[currentTestIndex];
  const pending = document.getElementById('test-options-list').dataset.pending;
  if (!pending) return;

  testAnswers[q.id] = pending;

  // Don't lock — allow re-answering
  // Just show submitted label
  document.getElementById('test-submit-q-btn').textContent = 'Update Answer';
  const label = document.getElementById('test-submitted-answer');
  label.style.display = 'inline';
  label.textContent = `Current answer: ${pending}`;

  // Update count
  const answeredCount = Object.keys(testAnswers).length;
  document.getElementById('test-answered-count').textContent =
    `${answeredCount} / ${testQuestions.length} answered`;

  // Show finish button if all answered
  if (answeredCount === testQuestions.length) {
    document.getElementById('test-finish-row').classList.remove('hidden');
    document.getElementById('test-finish-row').scrollIntoView({ behavior: 'smooth' });
  }
  // Auto advance to next question after short delay
  setTimeout(() => {
    if (currentTestIndex + 1 < testQuestions.length) {
      renderTestQuestion(currentTestIndex + 1);
    }
  }, 300);  
}

function testPrev() {
  if (currentTestIndex > 0) {
    renderTestQuestion(currentTestIndex - 1);
  }
}

function testNext() {
  if (currentTestIndex + 1 < testQuestions.length) {
    renderTestQuestion(currentTestIndex + 1);
  }
}

async function submitAllAnswers() {
  const btn = document.querySelector('#test-finish-row button');
  if (btn) { btn.disabled = true; btn.textContent = 'Calculating...'; }

  for (const q of testQuestions) {
    const userAnswer = testAnswers[q.id] || '?';
    await fetch('/test/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        test_session_id: testSessionId,
        question_id: q.id,
        user_answer: userAnswer
      })
    });
  }

  const res = await fetch(`/test/results/${testSessionId}`, {
    headers: authHeaders()  // ← this saves to TestHistory
  });
  const data = await res.json();

  document.getElementById('test-question-section').classList.add('hidden');
  document.getElementById('test-finish-row').classList.add('hidden');
  document.getElementById('test-results-section').classList.remove('hidden');
  showResults(data);
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/[&<>]/g, function(m) {
    if (m === '&') return '&amp;';
    if (m === '<') return '&lt;';
    if (m === '>') return '&gt;';
    return m;
  });
}

function showResults(data) {
  const pct = Math.round(data.accuracy * 100);
  document.getElementById('results-score').textContent = `${pct}%`;
  document.getElementById('results-label').textContent =
    `${data.correct} / ${data.total} correct`;

  const listEl = document.getElementById('results-list');
  listEl.innerHTML = '';

  data.results.forEach(r => {
    const div = document.createElement('div');
    div.className = `result-item ${r.is_correct ? 'correct-result' : 'wrong-result'}`;
    div.innerHTML = `
      <div class="result-q">${r.question_preview}</div>
      <div class="result-answers">
        <span>Your answer: <span class="${r.is_correct ? 'correct-ans' : 'wrong-ans'}">${r.user_answer}</span></span>
        <span>Correct: <span class="correct-ans">${r.correct_answer}</span></span>
      </div>
      <div class="result-explain-text hidden" style="margin-top:0.5rem;font-size:0.85rem;color:var(--text);font-family:'DM Mono',monospace;line-height:1.6;"></div>
      <div style="display:flex;gap:0.5rem;margin-top:0.5rem;">
        <button class="btn btn-secondary btn-sm" onclick="showResultExplain(${r.id}, this)">Why?</button>
         <!--<button class="btn btn-secondary btn-sm result-graph-btn" 
                data-graph-def="${escapeHtml(r.mermaid_graph)}"
                onclick="toggleResultGraph(this)">Show Reasoning Graph</button>-->
      </div>
      <div class="result-graph-container hidden" style="margin-top:1rem;">
        <div class="graph-container">
          <div class="result-graph-inner" style="width:100%;height:100%;"></div>
        </div>
      </div>`;
    listEl.appendChild(div);
  });
}

async function renderGraphIntoElement(containerEl, mermaidDefinition) {
  // Clear previous content
  containerEl.innerHTML = '';

  const mermaidDiv = document.createElement('div');
  mermaidDiv.className = 'mermaid';
  mermaidDiv.textContent = mermaidDefinition;
  containerEl.appendChild(mermaidDiv);

  try {
    await mermaid.run({ nodes: [mermaidDiv] });
    const svg = mermaidDiv.querySelector('svg');
    if (svg) {
      svg.setAttribute('width', '100%');
      svg.setAttribute('height', '100%');
      svg.style.width = '100%';
      svg.style.height = '100%';
      svgPanZoom(svg, {
        zoomEnabled: true,
        controlIconsEnabled: true,
        fit: true,
        center: true,
        minZoom: 0.3,
        maxZoom: 5
      });
    }
  } catch (e) {
    console.error('Mermaid render error:', e);
    containerEl.innerHTML = `<pre style="padding:1rem;color:#333;font-size:0.8rem;">${mermaidDefinition}</pre>`;
  }
}

async function showResultExplain(questionId, btn) {
  btn.disabled = true;
  btn.textContent = 'Loading...';

  try {
    // Get ask session for this question
    const res = await fetch('/test/explain_question', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        test_session_id: testSessionId,
        question_id: questionId
      })
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    const explainData = await fetchExplain(data.ask_session_id);

     // Show answer text
    const container = btn.closest('.result-item');
    const textEl = container.querySelector('.result-explain-text');
    textEl.textContent = explainData.answer_raw || '';
    textEl.classList.remove('hidden');

    // Pre-render graph but keep hidden, show button
    const graphContainer = container.querySelector('.result-graph-container');
    const graphInner = container.querySelector('.result-graph-inner');
    const graphBtn = container.querySelector('.result-graph-btn');

    graphInner.innerHTML = '';
    const mermaidDiv = document.createElement('div');
    mermaidDiv.className = 'mermaid';
    mermaidDiv.textContent = explainData.mermaid;
    graphInner.appendChild(mermaidDiv);
    await mermaid.run({ nodes: [mermaidDiv] });
    const svg = mermaidDiv.querySelector('svg');
    if (svg) {
      svg.setAttribute('width', '100%');
      svg.setAttribute('height', '100%');
      svg.style.width = '100%';
      svg.style.height = '100%';
    }

    graphBtn.classList.remove('hidden');
    btn.textContent = 'Explained ✓';
    btn.disabled = true;

  } catch(e) {
    btn.textContent = 'Error';
    btn.disabled = false;
    console.error(e);
  }
}

async function toggleResultGraph(btn) {
  const resultItem = btn.closest('.result-item');
  const graphContainer = resultItem.querySelector('.result-graph-container');
  const innerContainer = resultItem.querySelector('.result-graph-inner');
  const isHidden = graphContainer.classList.contains('hidden');

  if (isHidden) {
    // Show container
    graphContainer.classList.remove('hidden');
    btn.textContent = 'Hide Graph';

    // If not yet rendered, render now
    if (!innerContainer.hasAttribute('data-rendered')) {
      const graphDef = btn.getAttribute('data-graph-def');
      if (graphDef) {
        await renderGraphIntoElement(innerContainer, graphDef);
        innerContainer.setAttribute('data-rendered', 'true');
      } else {
        innerContainer.innerHTML = '<p style="color:red;">No graph definition available.</p>';
      }
    } else {
      // Already rendered – just re-apply pan/zoom if needed
      const svg = innerContainer.querySelector('svg');
      if (svg) {
        svgPanZoom(svg, { zoomEnabled: true, controlIconsEnabled: true, fit: true, center: true });
      }
    }
  } else {
    // Hide container
    graphContainer.classList.add('hidden');
    btn.textContent = 'Show Reasoning Graph';
  }
}

function resetTest() {
  const btn = document.querySelector('#test-finish-row button');
  if (btn) { btn.disabled = false; btn.textContent = 'See Results →'; }
  testSessionId = null;
  testQuestions = [];
  testAnswers = {};
  currentTestIndex = 0;
  document.getElementById('test-results-section').classList.add('hidden');
  document.getElementById('test-question-section').classList.add('hidden');
  document.getElementById('test-finish-row').classList.add('hidden');
  document.getElementById('test-setup-section').classList.remove('hidden');
}

async function toggleTestHistory() {
  const panel = document.getElementById('test-history-panel');
  const btn = event.target;
  if (panel.classList.contains('hidden')) {
    panel.classList.remove('hidden');
    btn.textContent = 'Hide History';
    await loadTestHistory();
  } else {
    panel.classList.add('hidden');
    btn.textContent = 'Show History';
  }
}

async function loadTestHistory() {
  if (!authToken) return;
  try {
    const res = await fetch('/history/test', { headers: authHeaders() });
    const data = await res.json();
    renderTestHistory(data.history);
  } catch(e) {
    console.error('Failed to load test history:', e);
  }
}

function renderTestHistory(history) {
  const listEl = document.getElementById('test-history-list');
  if (!history || history.length === 0) {
    listEl.innerHTML = '<div style="color:var(--text-muted);font-size:0.8rem;text-align:center;padding:0.5rem;">No test history yet.</div>';
    return;
  }
  listEl.innerHTML = '';
  history.forEach(h => {
    const pct = Math.round(h.accuracy * 100);
    const color = pct >= 70 ? '#00c896' : pct >= 50 ? '#f5a623' : '#ff6b6b';
    const div = document.createElement('div');
    div.style.cssText = 'display:flex;justify-content:space-between;align-items:center;padding:0.6rem 0.75rem;background:var(--surface2);border-radius:8px;margin-bottom:0.5rem;';
    div.innerHTML = `
      <div>
        <div style="font-family:'DM Mono',monospace;font-size:0.8rem;color:var(--text);">${h.correct} / ${h.total} correct</div>
        <div style="font-family:'DM Mono',monospace;font-size:0.7rem;color:var(--text-muted);">${new Date(h.created_at).toLocaleDateString()}</div>
      </div>
      <div style="font-family:'DM Serif Display',serif;font-size:1.5rem;color:${color};">${pct}%</div>`;
    listEl.appendChild(div);
  });
}

// ── Auth ──────────────────────────────────────────────────────────────────────
let currentAuthTab = 'login';
let authToken = localStorage.getItem('medrag_token');
let currentUsername = localStorage.getItem('medrag_username');

async function initAuth() {
  if (authToken) {
    // Verify token is still valid
    try {
      const res = await fetch('/auth/me', {
        headers: { 'Authorization': `Bearer ${authToken}` }
      });
      if (res.ok) {
        const data = await res.json();
        showApp(data.username);
        return;
      }
    } catch(e) {}
    // Token invalid
    localStorage.removeItem('medrag_token');
    localStorage.removeItem('medrag_username');
    authToken = null;
  }
  // Show login overlay
  document.getElementById('auth-overlay').style.display = 'flex';
}

function switchAuthTab(tab) {
  currentAuthTab = tab;
  document.getElementById('auth-btn-label').textContent = 
    tab === 'login' ? 'Login' : 'Register';
  document.getElementById('auth-username').value = '';
  document.getElementById('auth-password').value = '';
  document.getElementById('auth-error').style.display = 'none';

  const loginBtn = document.getElementById('login-tab-btn');
  const registerBtn = document.getElementById('register-tab-btn');
  
  if (tab === 'login') {
    loginBtn.style.background = 'var(--accent)';
    loginBtn.style.color = '#0d0f12';
    loginBtn.style.fontWeight = '600';
    registerBtn.style.background = 'transparent';
    registerBtn.style.color = 'var(--text-muted)';
    registerBtn.style.fontWeight = 'normal';
  } else {
    registerBtn.style.background = 'var(--accent)';
    registerBtn.style.color = '#0d0f12';
    registerBtn.style.fontWeight = '600';
    loginBtn.style.background = 'transparent';
    loginBtn.style.color = 'var(--text-muted)';
    loginBtn.style.fontWeight = 'normal';
  }
}

async function submitAuth() {
  const username = document.getElementById('auth-username').value.trim();
  const password = document.getElementById('auth-password').value;
  const errorEl = document.getElementById('auth-error');
  errorEl.style.display = 'none';

  if (!username || !password) {
    errorEl.textContent = 'Please fill in all fields.';
    errorEl.style.display = 'block';
    return;
  }

  const endpoint = currentAuthTab === 'login' ? '/auth/login' : '/auth/register';

  try {
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    });
    
    // Check content type before parsing
    const contentType = res.headers.get('content-type');
    if (!contentType || !contentType.includes('application/json')) {
      errorEl.textContent = 'Server error. Please try again.';
      errorEl.style.display = 'block';
      return;
    }
    
    const data = await res.json();

    if (!res.ok) {
      errorEl.textContent = data.detail || 'Error occurred.';
      errorEl.style.display = 'block';
      return;
    }

    authToken = data.token;
    localStorage.setItem('medrag_token', authToken);
    localStorage.setItem('medrag_username', data.username);
    showApp(data.username);

  } catch(e) {
    errorEl.textContent = `Error: ${e.message}`;
    errorEl.style.display = 'block';
  }
}

function showApp(username) {
  currentUsername = username;
  document.getElementById('auth-overlay').style.display = 'none';
  document.getElementById('sidebar-username').textContent = `// ${username}`;
  document.getElementById('auth-username').value = '';
  document.getElementById('auth-password').value = '';
  loadAskHistory();
}

function logout() {
  localStorage.removeItem('medrag_token');
  localStorage.removeItem('medrag_username');
  authToken = null;
  currentUsername = null;
  document.getElementById('auth-overlay').style.display = 'flex';
  document.getElementById('ask-history-list').innerHTML =
    '<div style="color:var(--text-muted);font-size:0.75rem;padding:0.5rem;">No history yet.</div>';
}

function renderAskHistory(history) {
  const listEl = document.getElementById('ask-history-list');
  if (!history || history.length === 0) {
    listEl.innerHTML = '<div style="color:var(--text-muted);font-size:0.75rem;padding:0.5rem;">No history yet.</div>';
    return;
  }
  listEl.innerHTML = '';
  history.forEach(h => {
    const item = document.createElement('div');
    item.className = 'history-item';
    item.innerHTML = `
      <div class="history-item-content" onclick="loadHistoryItem(${JSON.stringify(h).replace(/"/g, '&quot;')})">
        <div class="history-item-q">${h.question}</div>
        <div class="history-item-meta">
          <span style="color:var(--accent);">${h.answer && h.answer.length === 1 ? h.answer : ''}</span>
          <span>${new Date(h.created_at).toLocaleDateString()}</span>
        </div>
      </div>
      <button class="history-delete-btn" onclick="deleteHistoryItem(${h.id}, this)" title="Delete">✕</button>`;
    listEl.appendChild(item);
  });
}

function loadHistoryItem(h) {
  if (!authToken) {
    explainBtn.textContent = 'Login to regenerate graph';
    explainBtn.disabled = true;
    return;
  } // guest can't view history
  // If on test tab, warn first
  const testInProgress = testSessionId &&
    !document.getElementById('test-question-section').classList.contains('hidden');
  if (testInProgress) {
    const confirmed = confirm('You are in the middle of a test. Viewing history will end your test. Continue?');
    if (!confirmed) return;
    resetTest();
  }

  // Switch to ask tab without resetting
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.sidebar-tab').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-ask').classList.add('active');
  document.getElementById('nav-ask').classList.add('active');

  document.getElementById('ask-center-wrapper').classList.add('has-answer');  
  // Mark active history item
  document.querySelectorAll('.history-item').forEach(el => el.classList.remove('active-history'));
  event.currentTarget.closest('.history-item').classList.add('active-history');

  document.getElementById('input-text').value = h.question_full || h.question;

  const answerTextEl = document.getElementById('answer-text');
  answerTextEl.className = 'answer-text';
  document.getElementById('answer-letter').textContent = (h.answer && h.answer.length === 1) ? h.answer : '';
  answerTextEl.textContent = h.answer_raw || '';
  document.getElementById('meta-context').textContent = h.context_used ? 'YES' : 'NO';
  document.getElementById('meta-score').textContent = h.best_score ? h.best_score.toFixed(4) : '—';
  document.getElementById('answer-section').classList.remove('hidden');

  // Keywords
  const kwContainer = document.getElementById('keywords-container');
  kwContainer.innerHTML = '';
  if (h.keywords) {
    h.keywords.split(',').map(k => k.trim()).filter(k => k).forEach(kw => {
      const tag = document.createElement('span');
      tag.className = 'keyword-tag';
      tag.textContent = kw;
      kwContainer.appendChild(tag);
    });
    document.getElementById('keywords-section').classList.remove('hidden');
  } else {
    document.getElementById('keywords-section').classList.add('hidden');
  }

  // Sources
  if (h.sources && h.sources.length > 0) {
    const srcContainer = document.getElementById('sources-container');
    srcContainer.innerHTML = '';
    h.sources.forEach(s => {
      srcContainer.innerHTML += `
        <div class="source-item">
          <div class="source-score">${s.score ? s.score.toFixed(4) : '—'}</div>
          <div class="source-info">
            <div class="book">${s.book || 'Unknown'}</div>
            <div class="section">${s.section || ''} ${s.node_id ? '· node: ' + s.node_id : ''}</div>
          </div>
        </div>`;
    });
    document.getElementById('sources-section').classList.remove('hidden');
  } else {
    document.getElementById('sources-section').classList.add('hidden');
  }
  // Always show explain button
  currentSessionId = null;
  document.getElementById('graph-section').classList.add('hidden');

  const explainBtn = document.getElementById('explain-btn');
  const explainRow = document.getElementById('explain-row');
  const explainSpinner = document.getElementById('explain-spinner');

  explainRow.classList.remove('hidden');
  explainBtn.disabled = false;

  if (h.mermaid_graph) {
    explainBtn.onclick = async () => {
      const btn = document.getElementById('explain-btn');
      const spinner = document.getElementById('explain-spinner');
      if (!btn || !spinner) return;
      btn.disabled = true;
      spinner.style.display = 'block';
      await renderStoredMermaid(h.mermaid_graph);
      btn.disabled = false;
      spinner.style.display = 'none';
    };
  } else {
    explainBtn.onclick = async () => {
      const btn = document.getElementById('explain-btn');
      const spinner = document.getElementById('explain-spinner');
      if (!btn || !spinner) return;
      btn.disabled = true;
      spinner.style.display = 'block';
      try {
        const res = await fetch('/explain_from_history', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...authHeaders() },
          body: JSON.stringify({
            question: h.question_full || h.question,
            answer_letter: h.answer,
            context_used: h.context_used
          })
        });
        const data = await res.json();
        console.log('=== /explain_from_history response ===', data); 
        await renderGraph(data, 'graph-container-inner', 'graph-label', 'graph-section');
        allHistory = allHistory.map(item =>
          item.id === h.id ? { ...item, mermaid_graph: data.mermaid } : item
        );
        h.mermaid_graph = data.mermaid;
      } catch(e) {
        console.error('Re-explain failed:', e);
      } finally {
        const btn2 = document.getElementById('explain-btn');
        const spinner2 = document.getElementById('explain-spinner');
        if (btn2) btn2.disabled = false;
        if (spinner2) spinner2.style.display = 'none';
      }
    };
  }
  window.scrollTo({ top: 0, behavior: 'smooth' });
}  

async function renderStoredMermaid(mermaidText) {
  const data = {
    mermaid: mermaidText,
    from_internal_knowledge: mermaidText.includes('Internal Knowledge')
  };
  await renderGraph(data, 'graph-container-inner', 'graph-label', 'graph-section');
}

async function deleteHistoryItem(id, btn) {
  if (!authToken) return;
  try {
    const res = await fetch(`/history/ask/${id}`, {
      method: 'DELETE',
      headers: authHeaders()
    });
    if (res.ok) {
      const item = btn.closest('.history-item');
      const wasActive = item.classList.contains('active-history');
      item.remove();

      // If deleted the currently viewed item, reset ask page
      if (wasActive) {
        document.getElementById('input-text').value = '';
        ['answer-section','keywords-section','sources-section','graph-section','explain-row']
          .forEach(id => document.getElementById(id).classList.add('hidden'));
        currentSessionId = null;
      }

      // Update allHistory
      allHistory = allHistory.filter(h => h.id !== id);

      const list = document.getElementById('ask-history-list');
      if (list.children.length === 0) {
        list.innerHTML = '<div style="color:var(--text-muted);font-size:0.75rem;padding:0.5rem;">No history yet.</div>';
      }
    }
  } catch(e) {
    console.error('Delete failed:', e);
  }
}

// Add auth header to all fetch calls that need it
function authHeaders() {
  return authToken ? { 'Authorization': `Bearer ${authToken}` } : {};
}

// Call initAuth when page loads
window.addEventListener('load', initAuth);

function continueAsGuest() {
  authToken = null;
  currentUsername = null;
  document.getElementById('auth-overlay').style.display = 'none';
  document.getElementById('sidebar-username').textContent = '// guest';
  
  // Hide history section for guest
  document.getElementById('ask-history-list').innerHTML = 
    '<div style="color:var(--text-muted);font-size:0.75rem;padding:0.5rem;">Login to view history.</div>';
}
