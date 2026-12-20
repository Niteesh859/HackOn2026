import '@testing-library/jest-dom/vitest';
import { configure } from '@testing-library/react';

// CI and local machines can be busy; avoid flaky 1s findBy* failures.
configure({ asyncUtilTimeout: 8000 });
