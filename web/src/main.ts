import { mount } from 'svelte';
import { openDownloads } from './lib/downloads.svelte';
import App from './App.svelte';
import { getLocale } from './paraglide/runtime.js';
import '@fontsource/barlow/latin-400.css';
import '@fontsource/barlow/latin-ext-400.css';
import '@fontsource/barlow/latin-500.css';
import '@fontsource/barlow/latin-ext-500.css';
import '@fontsource/barlow/latin-600.css';
import '@fontsource/barlow/latin-ext-600.css';
import '@fontsource/barlow/latin-700.css';
import '@fontsource/barlow/latin-ext-700.css';
import '@fontsource/leckerli-one/latin-400.css';
import './app.css';

if (import.meta.env.PROD) void navigator.serviceWorker?.register('/sw.js');
await openDownloads().catch(() => {}); // without storage, episodes are streamed

document.documentElement.lang = getLocale();
mount(App, { target: document.getElementById('app')! });
