import { mount } from 'svelte';
import { openDownloads } from './lib/downloads.svelte';
import App from './App.svelte';
import './app.css';

if (import.meta.env.PROD) void navigator.serviceWorker?.register('/sw.js');
await openDownloads().catch(() => {}); // without storage, episodes are streamed

mount(App, { target: document.getElementById('app')! });
