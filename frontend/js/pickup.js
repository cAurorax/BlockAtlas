import { mountPickup } from './packs/pickup-form.js';
import {item} from './shared/items.js';
import {toggleTheme,syncThemeButtons} from './shared/voxel-3d.js';

document.querySelector('.brand').insertAdjacentHTML('afterbegin',item('bench',27));
syncThemeButtons();
document.querySelector('[data-theme-toggle]').onclick=toggleTheme;
mountPickup(document.querySelector('form'), document.querySelector('#bag'));
