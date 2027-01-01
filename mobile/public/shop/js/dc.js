// Tiny runtime that renders a "design component" template (the same {{holes}}, <sc-if> and
// <sc-for> format the Claude Design mockup used) with Preact. The page markup lives in the
// <template id="app-tpl"> in index.html; the logic lives in app.js (a class with renderVals()).
import { h, render, Component } from './preact.module.js';

const HOLE = /\{\{\s*([^}]+?)\s*\}\}/g;
const WHOLE = /^\{\{\s*([^}]+?)\s*\}\}$/;
const TEXT_INPUTS = { text: 1, search: 1, email: 1, tel: 1, password: 1, number: 1, url: 1, '': 1 };

function lookup(path, scope) {
  if (path === 'true') return true;
  if (path === 'false') return false;
  const parts = path.split('.');
  let v = scope[parts[0]];
  for (let i = 1; i < parts.length && v != null; i++) v = v[parts[i]];
  return v;
}
const str = (v) => (v == null || v === false ? '' : String(v));
const interp = (s, scope) => s.replace(HOLE, (_, p) => str(lookup(p, scope)));
const attrVal = (s, scope) => { const m = s.match(WHOLE); return m ? lookup(m[1], scope) : interp(s, scope); };

function eventName(el, name) {
  const n = name.slice(2);
  if (n === 'change') {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'textarea' || (tag === 'input' && (TEXT_INPUTS[type] || type.includes('{{')))) return 'onInput';
    return 'onChange';
  }
  const map = { click: 'onClick', touchstart: 'onTouchStart', touchend: 'onTouchEnd', input: 'onInput', submit: 'onSubmit', keydown: 'onKeyDown' };
  return map[n] || 'on' + n[0].toUpperCase() + n.slice(1);
}

function compile(node) {
  if (node.nodeType === 3) {
    const t = node.nodeValue;
    if (!t.includes('{{')) return () => t;
    const m = t.match(WHOLE);
    return m ? (s) => str(lookup(m[1], s)) : (s) => interp(t, s);
  }
  if (node.nodeType !== 1) return () => null;
  const tag = node.tagName.toLowerCase();
  const kids = Array.from(node.childNodes).map(compile);
  const renderKids = (s) => kids.map((k) => k(s));
  if (tag === 'helmet') return () => null;
  if (tag === 'sc-if') {
    const cond = node.getAttribute('value') || '';
    return (s) => (attrVal(cond, s) ? renderKids(s) : null);
  }
  if (tag === 'sc-for') {
    const list = node.getAttribute('list') || '';
    const as = node.getAttribute('as') || 'item';
    return (s) => {
      const items = attrVal(list, s) || [];
      return items.map((item, i) => renderKids(Object.assign(Object.create(s), { [as]: item, $index: i })));
    };
  }
  const attrs = Array.from(node.attributes).filter((a) => !a.name.startsWith('hint-'));
  return (s) => {
    const props = {};
    for (const a of attrs) {
      if (a.name.startsWith('on')) {
        const fn = attrVal(a.value, s);
        if (typeof fn === 'function') props[eventName(node, a.name)] = fn;
        continue;
      }
      const v = attrVal(a.value, s);
      if (a.name === 'disabled' || a.name === 'checked') props[a.name] = v === true || v === 'true';
      else props[a.name] = v;
    }
    return h(tag, props, ...renderKids(s));
  };
}

export class DCLogic extends Component {
  render() {
    const vals = this.renderVals();
    return h('div', { style: 'display:contents' }, DCLogic.template(vals));
  }
}

export function mount(templateEl, Logic, root, props) {
  const frag = templateEl.content;
  const roots = Array.from(frag.childNodes).map(compile);
  DCLogic.template = (vals) => roots.map((r) => r(vals));
  render(h(Logic, props || {}), root);
}
