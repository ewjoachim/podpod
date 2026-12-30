import { MediaQuery } from 'svelte/reactivity';

/** Room for the side column. */
export const wide = new MediaQuery('min-width: 1000px');
/** Room for a podcast's settings beside its episodes. */
export const extraWide = new MediaQuery('min-width: 1240px');
export const mouse = new MediaQuery('(min-width: 1000px) and (hover: hover)');
