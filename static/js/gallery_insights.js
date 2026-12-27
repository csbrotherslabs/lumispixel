(() => {
  const root = document.querySelector('#gallery-insights');
  if (!root) return;
  const period = root.querySelector('[name=period]');
  function dates() {
    root.querySelectorAll('[data-custom]').forEach(label => {
      label.hidden = period.value !== 'custom';
      label.querySelector('input').disabled = label.hidden;
    });
  }
  period.addEventListener('change', dates);
  dates();

  const table = root.querySelector('.gi-ranking table');
  if (!table) return;
  const body = table.tBodies[0];
  if (body.rows[0]?.cells.length === 4) {
    const headers = [...table.tHead.rows[0].cells];
    headers.forEach((th, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = th.textContent;
      th.replaceChildren(button);
      button.addEventListener('click', () => {
        const asc = th.hasAttribute('aria-sort') ? th.getAttribute('aria-sort') === 'descending' : index === 0;
        headers.forEach(cell => cell.removeAttribute('aria-sort'));
        th.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
        const value = row => row.cells[index].textContent.trim();
        const sorted = [...body.rows].sort((a,b) => (asc ? 1 : -1) *
          (index ? Number(value(a)) - Number(value(b)) : value(a).localeCompare(value(b))));
        body.append(...sorted);
      });
    });
  }

  const days = root.querySelector('.gi-days');
  const rows = [...days.querySelectorAll('tbody tr')].map(row => [...row.cells].map(cell => cell.textContent));
  if (!rows.length) return;
  const metric = root.querySelector('[data-gi-metric]');
  const plot = root.querySelector('.gi-plot');
  const svg = plot.querySelector('svg');
  const output = plot.querySelector('output');
  const last = rows.length - 1;
  let selected = last;
  function add(tag, attrs, text) {
    const el = document.createElementNS(svg.namespaceURI, tag);
    for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, value);
    if (text) el.textContent = text;
    svg.append(el);
    return el;
  }
  function draw() {
    const width = svg.clientWidth;
    if (!width) return;
    svg.replaceChildren();
    const label = metric.selectedOptions[0].text;
    const values = rows.map(row => Number(row[metric.selectedIndex + 1]));
    const peak = Math.max(...values);
    const step = Math.max(1, Math.ceil(peak / 4));
    const left = 54, span = width - left - 32;
    const x = i => left + span * (last ? i / last : 0.5);
    const y = v => 192 - v * 44 / step;
    const style = {fill:'#505664','font-size':12};
    svg.setAttribute('aria-label', label + ' by day. Use left and right arrows to inspect dates.');
    for (let n=0; n<=4; n++) {
      const level = y(n * step);
      add('line',{x1:left,x2:width-20,y1:level,y2:level,stroke:'#e3e6eb'});
      add('text',{...style,x:left-8,y:level+4,'text-anchor':'end'},String(n*step));
    }
    const ticks = Math.min(last,Math.max(1,Math.min(9,Math.floor(span/78))));
    for (let n=0; n<=ticks; n++) {
      const i = ticks ? Math.round(n*last/ticks) : 0;
      add('text',{...style,x:x(i),y:215,'text-anchor':'middle'},new Date(rows[i][0]+'T00:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric'}));
    }
    const line = values.map((v,i) => x(i)+','+y(v)).join(' ');
    add('polygon',{points:x(0)+',192 '+line+' '+x(last)+',192',fill:'currentColor',opacity:0.09});
    add('polyline',{points:line,stroke:'currentColor','stroke-width':2.5,fill:'none'});
    if (rows.length <= 45) {
      values.forEach((v,i) => add('circle',{cx:x(i),cy:y(v),r:3.5,fill:'white',stroke:'currentColor','stroke-width':2}));
    }
    const dot = add('circle',{r:5,fill:'currentColor'});
    function show(i) {
      selected = Math.max(0,Math.min(last,i));
      dot.setAttribute('cx',x(selected));
      dot.setAttribute('cy',y(values[selected]));
      output.textContent = peak ? rows[selected][0]+' · '+label+' · '+values[selected] :
        'No '+label.toLowerCase()+' in this period.';
    }
    show(selected);
    svg.onpointermove = svg.onpointerdown = e => show(Math.round((e.clientX-svg.getBoundingClientRect().left-left)*last/span));
    svg.onkeydown = e => {
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        show(selected + (e.key === 'ArrowRight' ? 1 : -1));
      }
    };
  }
  metric.hidden = plot.hidden = false;
  svg.setAttribute('tabindex','0');
  metric.addEventListener('change',draw);
  draw();
  days.open = false;
  new ResizeObserver(draw).observe(svg);
})();
