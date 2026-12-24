export const LANGUAGE_KEY = 'uberos.language';

export function resolveLanguage(saved, browserLanguage) {
  if (saved === 'en' || saved === 'ko') return saved;
  return /^ko(?:-|$)/i.test(browserLanguage ?? '') ? 'ko' : 'en';
}

export function loadLanguage() {
  try {
    return resolveLanguage(window.localStorage.getItem(LANGUAGE_KEY), navigator.language);
  } catch (error) {
    if (!(error instanceof DOMException) || error.name !== 'SecurityError') throw error;
    console.warn('Language preference storage is unavailable; using browser language.', error);
    return resolveLanguage(null, navigator.language);
  }
}

export function saveLanguage(language) {
  try {
    window.localStorage.setItem(LANGUAGE_KEY, language);
  } catch (error) {
    if (!(error instanceof DOMException) ||
        !['SecurityError', 'QuotaExceededError'].includes(error.name)) throw error;
    console.warn('Language preference could not be saved; it applies to this page only.', error);
  }
}

export const messages = {
  en: {
    openFoxglove: 'Open Foxglove ↗',
    run: 'Run',
    timedOut: 'Stopped after timeout',
    noRuns: 'No runs recorded',
    view3d: '3D view during experiments: connect in Foxglove Studio to',
    connect: '',
    addPanels: '(Add Map · LaserScan · TF · RobotModel panels)',
    duration: 'Duration (s)',
    latestMetrics: 'Latest experiment metrics',
    history: 'Run history',
    noResults: 'No experiment results yet.',
    noMetrics: 'No metrics',
    evaluating: 'Re-evaluating…',
    evaluate: 'Re-evaluate bag',
    log: 'Log',
    noLog: '(No log)',
    metricLabels: {
      matched_poses: 'Matched poses',
      ate_rmse_m: 'ATE RMSE (m)',
      ate_max_m: 'ATE max (m)',
      rpe_trans_rmse_m: 'RPE translation (m)',
      rpe_rot_rmse_deg: 'RPE rotation (deg)',
      duration_s: 'Interval (s)',
    },
  },
  ko: {
    openFoxglove: 'Foxglove 열기 ↗',
    run: '실행',
    timedOut: '타임아웃으로 종료됨',
    noRuns: '실행 기록 없음',
    view3d: '실험 중 3D 보기: Foxglove Studio에서',
    connect: '로 연결',
    addPanels: '(Map · LaserScan · TF · RobotModel 패널 추가)',
    duration: '길이(초)',
    latestMetrics: '최근 실험 지표',
    history: '실행 이력',
    noResults: '아직 실행 결과가 없습니다.',
    noMetrics: '지표 없음',
    evaluating: '재평가 중…',
    evaluate: 'bag 재평가',
    log: '로그',
    noLog: '(로그 없음)',
    metricLabels: {
      matched_poses: '매칭 포즈',
      ate_rmse_m: 'ATE RMSE (m)',
      ate_max_m: 'ATE max (m)',
      rpe_trans_rmse_m: 'RPE 변위 (m)',
      rpe_rot_rmse_deg: 'RPE 회전 (deg)',
      duration_s: '구간 (s)',
    },
  },
};
