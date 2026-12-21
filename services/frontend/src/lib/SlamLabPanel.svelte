<script>
  // Native UI for the services/experiment/server.py API: start/stop experiments,
  // inspect status, recent metrics and run history, and re-evaluate bags.
  // SLAM Lab 패널 (services/experiment/server.py API 의 네이티브 UI).
  // 실험 시작/중지, 상태, 최근 지표, 실행 이력과 bag 재평가를 제공한다.
  import { onMount } from 'svelte';
  import { loadLanguage, messages, saveLanguage } from './slamLabI18n.js';

  const API = '/experiment/api';
  const POLL_MS = 2000;
  // Foxglove WebSocket bridge (:8765 during experiments only), via single ingress.
  // Foxglove WebSocket bridge (실험 중에만 :8765). 단일 인그레스 경유 경로.
  const foxgloveUrl = `ws://${window.location.host}/foxglove`;

  let language = $state(loadLanguage());
  const text = $derived(messages[language]);

  function changeLanguage(event) {
    language = event.currentTarget.value;
    saveLanguage(language);
  }

  let status = $state({ state: 'idle', run_id: null, metrics: {}, exit_code: null, timed_out: false });
  let runs = $state([]);
  let actionError = $state('');
  let pollError = $state('');
  let log = $state('');
  let showLog = $state(false);
  let duration = $state(45);
  let busy = $state(false);
  let evaluating = $state('');

  const running = $derived(status.state === 'running');
  const maxAte = $derived(
    Math.max(0.001, ...runs.map((r) => Number(r.metrics?.ate_rmse_m) || 0))
  );

  async function call(path, init) {
    const res = await fetch(API + path, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
      ...init,
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || String(res.status));
    return body;
  }

  async function refresh() {
    try {
      status = await call('/status');
      runs = (await call('/results')).runs ?? [];
      if (showLog) log = (await call('/log')).log ?? '';
      pollError = '';
    } catch (err) {
      pollError = err instanceof Error ? err.message : String(err);
    }
  }

  async function start() {
    actionError = '';
    busy = true;
    try {
      await call('/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ duration: Number(duration) }),
      });
    } catch (err) {
      actionError = err instanceof Error ? err.message : String(err);
    } finally {
      busy = false;
      refresh();
    }
  }

  async function stop() {
    actionError = '';
    busy = true;
    try {
      await call('/stop', { method: 'POST' });
    } catch (err) {
      actionError = err instanceof Error ? err.message : String(err);
    } finally {
      busy = false;
      refresh();
    }
  }

  async function evaluate(runId) {
    actionError = '';
    evaluating = runId;
    try {
      await call(`/runs/${runId}/evaluate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      });
    } catch (err) {
      actionError = err instanceof Error ? err.message : String(err);
    } finally {
      evaluating = '';
      refresh();
    }
  }

  function fmt(value, digits = 4) {
    return typeof value === 'number' ? value.toFixed(digits) : (value ?? '–');
  }

  function barWidth(ate) {
    return `${Math.round((100 * (Number(ate) || 0)) / maxAte)}%`;
  }

  onMount(() => {
    refresh();
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  });
</script>

<div class="slam-lab" lang={language}>
  <header class="slam-head">
    <h2>SLAM Lab</h2>
    <span class="slam-status" class:running={running} class:done={status.state === 'finished'}>
      {status.state}
    </span>
    <a class="foxglove-link" href="https://studio.foxglove.dev" target="_blank" rel="noreferrer">
      {text.openFoxglove}
    </a>
    <select aria-label="Language" value={language} onchange={changeLanguage}>
      <option value="en">English</option>
      <option value="ko">한국어 (Korean)</option>
    </select>
  </header>

  <p class="slam-meta">
    {#if status.run_id}
      {text.run} <code>{status.run_id}</code>
      {#if status.elapsed_s !== null}· {status.elapsed_s}s{#if status.duration} / {status.duration}s{/if}{/if}
      {#if status.exit_code !== null}· exit {status.exit_code}{/if}
      {#if status.timed_out}· <span class="warn">{text.timedOut}</span>{/if}
    {:else}
      {text.noRuns}
    {/if}
  </p>
  <p class="slam-hint">
    {text.view3d} <code>{foxgloveUrl}</code> {text.connect}
    {text.addPanels}
  </p>

  <div class="slam-controls">
    <label>
      {text.duration}
      <input type="number" min="10" max="600" bind:value={duration} />
    </label>
    <button onclick={start} disabled={busy || running}>Start</button>
    <button onclick={stop} disabled={busy || !running}>Stop</button>
  </div>

  {#if actionError || pollError}
    <p class="slam-error">{actionError || pollError}</p>
  {/if}

  {#if Object.keys(status.metrics ?? {}).length}
    <h3>{text.latestMetrics}</h3>
    <table class="slam-metrics">
      <tbody>
        {#each Object.entries(status.metrics) as [key, value]}
          <tr><th>{text.metricLabels[key] ?? key}</th><td>{fmt(value)}</td></tr>
        {/each}
      </tbody>
    </table>
  {/if}

  <h3>{text.history}</h3>
  {#if runs.length === 0}
    <p class="slam-empty">{text.noResults}</p>
  {:else}
    <ul class="slam-runs">
      {#each runs as run}
        <li>
          <div class="run-line">
            <code class="run-id">{run.run_id}</code>
            {#if run.metrics?.ate_rmse_m !== undefined}
              <span class="run-ate">ATE {fmt(run.metrics.ate_rmse_m)} m</span>
            {:else}
              <span class="run-ate muted">{text.noMetrics}</span>
            {/if}
            <button
              class="run-eval"
              onclick={() => evaluate(run.run_id)}
              disabled={evaluating === run.run_id || running}
            >
              {evaluating === run.run_id ? text.evaluating : text.evaluate}
            </button>
            {#if run.offline_metrics?.ate_rmse_m !== undefined}
              <span class="run-offline">offline ATE {fmt(run.offline_metrics.ate_rmse_m)} m</span>
            {/if}
          </div>
          {#if run.metrics?.ate_rmse_m !== undefined}
            <div class="run-bar"><span style="width: {barWidth(run.metrics.ate_rmse_m)}"></span></div>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}

  <details bind:open={showLog}>
    <summary>{text.log}</summary>
    <pre>{log || text.noLog}</pre>
  </details>
</div>

<style>
  .slam-lab {
    height: 100%;
    overflow: auto;
    padding: 0.8rem 1rem;
    background: var(--uberos-panel);
    color: var(--uberos-text);
    font-size: 0.9rem;
  }
  .slam-head {
    display: flex;
    align-items: center;
    gap: 0.8rem;
    flex-wrap: wrap;
  }
  .foxglove-link {
    margin-left: auto;
    color: var(--uberos-accent);
    font-size: 0.8rem;
    text-decoration: none;
  }
  .foxglove-link:hover {
    text-decoration: underline;
  }
  .slam-hint {
    margin: 0.2rem 0 0.6rem;
    color: var(--uberos-muted);
    font-size: 0.8rem;
  }
  h2 {
    margin: 0;
    font-size: 1.1rem;
  }
  h3 {
    margin: 1.1rem 0 0.4rem;
    font-size: 0.95rem;
    color: var(--uberos-accent);
  }
  .slam-status {
    padding: 0.05rem 0.55rem;
    border-radius: 999px;
    border: 1px solid var(--uberos-muted);
    color: var(--uberos-muted);
    text-transform: uppercase;
    font-size: 0.72rem;
    letter-spacing: 0.04em;
  }
  .slam-status.running {
    border-color: var(--uberos-warn);
    color: var(--uberos-warn);
  }
  .slam-status.done {
    border-color: var(--uberos-ok);
    color: var(--uberos-ok);
  }
  .slam-meta {
    margin: 0.5rem 0;
    color: var(--uberos-muted);
  }
  .slam-controls {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex-wrap: wrap;
  }
  .slam-controls input {
    width: 5rem;
    margin-left: 0.3rem;
    padding: 0.25rem 0.4rem;
    border: 1px solid var(--uberos-muted);
    border-radius: 5px;
    background: var(--uberos-bg);
    color: var(--uberos-text);
  }
  button {
    padding: 0.3rem 0.8rem;
    border: 1px solid var(--uberos-accent);
    border-radius: 5px;
    background: transparent;
    color: var(--uberos-accent);
    cursor: pointer;
  }
  button:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .slam-error {
    color: var(--uberos-err);
    margin: 0.6rem 0;
  }
  .warn {
    color: var(--uberos-warn);
  }
  .muted {
    color: var(--uberos-muted);
  }
  table.slam-metrics {
    border-collapse: collapse;
    min-width: 16rem;
  }
  .slam-metrics th,
  .slam-metrics td {
    border: 1px solid #313244;
    padding: 0.2rem 0.6rem;
    text-align: left;
  }
  .slam-metrics th {
    color: var(--uberos-muted);
    font-weight: 500;
  }
  .slam-runs {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .slam-runs li {
    padding: 0.35rem 0;
    border-bottom: 1px solid #313244;
  }
  .run-line {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    flex-wrap: wrap;
  }
  .run-id {
    font-family: Consolas, monospace;
    font-size: 0.82rem;
  }
  .run-ate {
    min-width: 8.5rem;
  }
  .run-offline {
    color: var(--uberos-ok);
    font-size: 0.8rem;
  }
  .run-eval {
    padding: 0.1rem 0.5rem;
    font-size: 0.78rem;
  }
  .run-bar {
    height: 4px;
    margin-top: 0.25rem;
    background: #313244;
    border-radius: 2px;
    max-width: 24rem;
  }
  .run-bar span {
    display: block;
    height: 100%;
    background: var(--uberos-accent);
    border-radius: 2px;
  }
  details {
    margin-top: 1rem;
  }
  pre {
    background: #11111b;
    padding: 0.6rem;
    max-height: 14rem;
    overflow: auto;
    border-radius: 6px;
    font-size: 0.78rem;
  }
</style>
