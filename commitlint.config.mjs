export default {
  extends: ['@commitlint/config-conventional'],
  rules: {
    'type-enum': [
      2,
      'always',
      [
        'feat',
        'fix',
        'docs',
        'style',
        'refactor',
        'perf',
        'test',
        'build',
        'ci',
        'chore',
        'revert'
      ]
    ],
    'scope-empty': [2, 'never'],
    'scope-enum': [
      1,
      'always',
      [
        'infra',
        'runtime',
        'perception',
        'tracker',
        'voice',
        'gaze',
        'identity',
        'behavior',
        'rules',
        'evaluation',
        'orchestrator',
        'interfaces',
        'frontend',
        'config',
        'docs',
        'tools',
        'tests',
        'ci'
      ]
    ],
    'subject-empty': [2, 'never'],
    'subject-full-stop': [2, 'never', '.'],
    'subject-max-length': [1, 'always', 50],
    'header-max-length': [2, 'always', 100],
    'body-max-line-length': [0],
    'footer-max-line-length': [0]
  }
}
