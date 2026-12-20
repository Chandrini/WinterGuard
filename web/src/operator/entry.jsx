if (location.pathname.startsWith('/simulation-lab')) {
  document.title = 'WinterGuard | Simulation Lab';
  import('../main');
} else {
  import('./Onboarding');
}
