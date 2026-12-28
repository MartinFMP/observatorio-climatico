/* Native editable Excel charts. JSZip must be embedded before this script. */
(function (root) {
  'use strict';
  const MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
  const NS = {
    sheet: 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
    rel: 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    pkg: 'http://schemas.openxmlformats.org/package/2006/relationships',
    chart: 'http://schemas.openxmlformats.org/drawingml/2006/chart',
    draw: 'http://schemas.openxmlformats.org/drawingml/2006/main',
    anchor: 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'
  };
  const declaration = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
  const escape = value => String(value ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&apos;');
  const text = value => String(value ?? '').replace(/<[^>]*>/g, '');
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const numeric = value => value === null || value === undefined || value === '' || typeof value === 'boolean'
    ? null : Number.isFinite(Number(value)) ? Number(value) : null;

  function column(index) {
    let result = '';
    for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) result = String.fromCharCode(65 + (n - 1) % 26) + result;
    return result;
  }

  function rgb(value, fallback = '1463FF') {
    if (typeof value !== 'string') return fallback;
    const hex = value.match(/^#([a-f\d]{3}|[a-f\d]{6})$/i);
    if (hex) return (hex[1].length === 3 ? [...hex[1]].map(c => c + c).join('') : hex[1]).toUpperCase();
    const channels = value.match(/^rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)/i);
    if (channels) return channels.slice(1, 4).map(n => Math.max(0, Math.min(255, Number(n))).toString(16).padStart(2, '0')).join('').toUpperCase();
    return ({black: '000000', white: 'FFFFFF', red: 'FF0000', blue: '0000FF', green: '008000', gray: '808080', grey: '808080'})[value.toLowerCase()] || fallback;
  }

  function normalized(chart, context) {
    const traces = (chart?.data || []).filter(trace => trace.visible !== false && trace.visible !== 'legendonly'
      && Array.isArray(trace.y) && (trace.type === undefined || ['scatter', 'scattergl'].includes(trace.type)));
    if (!traces.length) throw new Error('No hay series visibles para exportar.');
    const axis = chart.layout?.xaxis || {};
    const allX = traces.flatMap(trace => trace.x || trace.y.map((_, index) => index));
    const numericX = allX.every(finite);
    let keys, labels;
    if (Array.isArray(context.labels) && context.labels.length) {
      labels = [...context.labels].map(String);
      keys = Array.isArray(context.xValues) ? [...context.xValues] : numericX ? labels.map((_, i) => i) : [...labels];
      if (keys.length !== labels.length) throw new Error('Las etiquetas y posiciones del eje deben tener la misma longitud.');
    } else {
      keys = Array.isArray(axis.categoryarray) ? [...axis.categoryarray] : [...new Set(allX)];
      if (numericX && !axis.categoryarray) keys.sort((a, b) => a - b);
      const ticks = new Map((axis.tickvals || []).map((value, index) => [value, axis.ticktext?.[index] ?? value]));
      labels = keys.map(value => String(ticks.get(value) ?? value));
    }
    if (!keys.length || keys.length > 1048575) throw new Error('El gráfico no tiene categorías válidas para Excel.');
    const series = traces.map((trace, index) => {
      const values = new Map((trace.x || trace.y.map((_, i) => i)).map((x, i) => [x, numeric(trace.y[i])]));
      return {trace, name: text(trace.name ?? `Serie ${index + 1}`), values: keys.map(key => values.get(key) ?? null)};
    });
    return {keys, labels, series};
  }

  function cell(address, value, style = 0) {
    if (value === null || value === undefined) return '';
    return finite(value) ? `<c r="${address}" s="${style}"><v>${value}</v></c>`
      : `<c r="${address}" s="${style}" t="inlineStr"><is><t xml:space="preserve">${escape(String(value).slice(0, 32767))}</t></is></c>`;
  }

  function worksheet(rows, drawing = false) {
    const width = drawing ? 16 : 24;
    const body = rows.map((row, index) => `<row r="${index + 1}">${row.map((value, col) => cell(`${column(col)}${index + 1}`, value, index === 0 ? 1 : finite(value) ? 2 : 0)).join('')}</row>`).join('');
    return declaration + `<worksheet xmlns="${NS.sheet}" xmlns:r="${NS.rel}">`
      + '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
      + `<sheetFormatPr defaultRowHeight="18"/><cols><col min="1" max="${rows[0]?.length || 1}" width="${width}" customWidth="1"/></cols>`
      + `<sheetData>${body}</sheetData>${drawing ? '<drawing r:id="rId1"/>' : ''}</worksheet>`;
  }

  function richTitle(value) {
    return `<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="1200"><a:latin typeface="Segoe UI"/></a:defRPr></a:pPr><a:r><a:rPr lang="es-PE"/><a:t>${escape(text(value))}</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>`;
  }

  function cache(tag, values) {
    const points = values.map((value, index) => value === null ? '' : `<c:pt idx="${index}"><c:v>${escape(value)}</c:v></c:pt>`).join('');
    return `<c:${tag}>${tag === 'numCache' ? '<c:formatCode>0.00</c:formatCode>' : ''}<c:ptCount val="${values.length}"/>${points}</c:${tag}>`;
  }

  function lineStyle(trace) {
    const mode = trace.mode || 'lines';
    const color = rgb(trace.line?.color || trace.marker?.color);
    const dash = ({solid: 'solid', dot: 'dot', dash: 'dash', longdash: 'lgDash', dashdot: 'dashDot', longdashdot: 'lgDashDot'})[trace.line?.dash] || 'solid';
    const width = Math.max(0.1, Number(trace.line?.width) || 2) * 9525;
    const opacity = finite(trace.opacity) ? Math.max(0, Math.min(1, trace.opacity)) : 1;
    const alpha = opacity < 1 ? `<a:alpha val="${Math.round(opacity * 100000)}"/>` : '';
    const fill = mode.includes('lines') ? `<a:solidFill><a:srgbClr val="${color}">${alpha}</a:srgbClr></a:solidFill><a:prstDash val="${dash}"/>` : '<a:noFill/>';
    return `<c:spPr><a:ln w="${Math.round(width)}">${fill}</a:ln></c:spPr>`;
  }

  function markerStyle(trace, pointSize) {
    if (!(trace.mode || 'lines').includes('markers')) return '<c:marker><c:symbol val="none"/></c:marker>';
    if (pointSize === 0 || (!Array.isArray(trace.marker?.size) && trace.marker?.size === 0)) return '<c:marker><c:symbol val="none"/></c:marker>';
    const symbol = typeof trace.marker?.symbol === 'string' ? trace.marker.symbol : 'circle';
    const base = symbol.replace(/-open$/, '');
    const shape = ({circle: 'circle', square: 'square', diamond: 'diamond', cross: 'plus', x: 'x', 'triangle-up': 'triangle', 'triangle-down': 'triangle', star: 'star'})[base] || 'circle';
    const color = rgb(trace.marker?.color || trace.line?.color);
    const requestedSize = pointSize ?? (Array.isArray(trace.marker?.size) ? 5 : trace.marker?.size);
    const size = Math.min(72, Math.max(2, Math.round(Number(requestedSize) || 5)));
    const fill = symbol.endsWith('-open') ? '<a:noFill/>' : `<a:solidFill><a:srgbClr val="${color}"/></a:solidFill>`;
    return `<c:marker><c:symbol val="${shape}"/><c:size val="${size}"/><c:spPr>${fill}<a:ln><a:solidFill><a:srgbClr val="${color}"/></a:solidFill></a:ln></c:spPr></c:marker>`;
  }

  function pointMarkers(trace, keys) {
    if (!Array.isArray(trace.marker?.size) || !(trace.mode || 'lines').includes('markers')) return '';
    const positions = new Map(keys.map((key, index) => [key, index]));
    const x = trace.x || trace.y.map((_, index) => index);
    return trace.marker.size.map((value, index) => {
      const size = numeric(value), position = positions.get(x[index]);
      if (size === null || size < 0 || position === undefined) return '';
      return `<c:dPt><c:idx val="${position}"/>${markerStyle(trace, size)}</c:dPt>`;
    }).join('');
  }

  function chartXml(model, layout, title) {
    const last = model.labels.length + 1;
    const lines = model.series.map(({trace, name, values}, index) => {
      const col = column(index + 1);
      return `<c:ser><c:idx val="${index}"/><c:order val="${index}"/><c:tx><c:strRef><c:f>'Datos'!$${col}$1</c:f>${cache('strCache', [name])}</c:strRef></c:tx>`
        + lineStyle(trace) + markerStyle(trace) + pointMarkers(trace, model.keys)
        + `<c:cat><c:strRef><c:f>'Datos'!$A$2:$A$${last}</c:f>${cache('strCache', model.labels)}</c:strRef></c:cat>`
        + `<c:val><c:numRef><c:f>'Datos'!$${col}$2:$${col}$${last}</c:f>${cache('numCache', values)}</c:numRef></c:val>`
        + `<c:smooth val="${trace.line?.shape === 'spline' ? 1 : 0}"/></c:ser>`;
    }).join('');
    const range = layout.yaxis?.range;
    const bounds = Array.isArray(range) && range.length === 2 && range.every(finite)
      ? `<c:max val="${Math.max(...range)}"/><c:min val="${Math.min(...range)}"/>` : '';
    const xTitle = typeof layout.xaxis?.title === 'object' ? layout.xaxis.title.text : layout.xaxis?.title;
    const yTitle = typeof layout.yaxis?.title === 'object' ? layout.yaxis.title.text : layout.yaxis?.title;
    const legendEntries = model.series.map(({trace}, index) => trace.showlegend === false
      ? `<c:legendEntry><c:idx val="${index}"/><c:delete val="1"/></c:legendEntry>` : '').join('');
    const textProperties = '<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="1000"><a:latin typeface="Segoe UI"/></a:defRPr></a:pPr><a:endParaRPr lang="es-PE"/></a:p></c:txPr>';
    return declaration + `<c:chartSpace xmlns:c="${NS.chart}" xmlns:a="${NS.draw}" xmlns:r="${NS.rel}"><c:lang val="es-PE"/><c:chart>`
      + richTitle(title) + '<c:autoTitleDeleted val="0"/><c:plotArea><c:layout/><c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
      + lines + '<c:axId val="100"/><c:axId val="200"/></c:lineChart>'
      + '<c:catAx><c:axId val="100"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/><c:axPos val="b"/>'
      + (xTitle ? richTitle(xTitle) : '') + '<c:tickLblPos val="nextTo"/>' + textProperties
      + '<c:crossAx val="200"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/></c:catAx>'
      + `<c:valAx><c:axId val="200"/><c:scaling><c:orientation val="minMax"/>${bounds}</c:scaling><c:delete val="0"/><c:axPos val="l"/>`
      + '<c:majorGridlines><c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="EDF1F4"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'
      + (yTitle ? richTitle(yTitle) : '') + '<c:numFmt formatCode="0.00" sourceLinked="0"/><c:tickLblPos val="nextTo"/>' + textProperties
      + '<c:crossAx val="100"/><c:crosses val="min"/><c:crossBetween val="between"/></c:valAx></c:plotArea>'
      + `<c:legend><c:legendPos val="b"/>${legendEntries}<c:layout/><c:overlay val="0"/>${textProperties}</c:legend>`
      + '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/><c:showDLblsOverMax val="0"/></c:chart>'
      + '<c:spPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:ln><a:noFill/></a:ln></c:spPr>' + textProperties + '</c:chartSpace>';
  }

  function relationships(items) {
    return declaration + `<Relationships xmlns="${NS.pkg}">${items.map(([id, type, target]) => `<Relationship Id="${id}" Type="${NS.rel}/${type}" Target="${escape(target)}"/>`).join('')}</Relationships>`;
  }

  async function buildChartWorkbook(chart, title, context = {}) {
    if (typeof root.JSZip !== 'function') throw new Error('No está disponible el componente local JSZip.');
    const model = normalized(chart, context);
    const zip = new root.JSZip();
    const stamp = new Date().toISOString();
    const info = [['Campo', 'Valor'], ['Título', title], ['Creado UTC', stamp],
      ...Object.entries(context).filter(([key]) => !['labels', 'xValues', 'note'].includes(key))
        .map(([key, value]) => [key, typeof value === 'object' ? JSON.stringify(value) : value])];
    zip.file('xl/worksheets/sheet1.xml', worksheet([['Mes', ...model.series.map(series => series.name)],
      ...model.labels.map((label, index) => [label, ...model.series.map(series => series.values[index])])], true));
    zip.file('xl/worksheets/sheet2.xml', worksheet(info));
    zip.file('xl/charts/chart1.xml', chartXml(model, chart.layout || {}, title));
    const anchorRow = model.labels.length + 4;
    zip.file('xl/drawings/drawing1.xml', declaration + `<xdr:wsDr xmlns:xdr="${NS.anchor}" xmlns:a="${NS.draw}"><xdr:twoCellAnchor>`
      + `<xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>${anchorRow}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>`
      + `<xdr:to><xdr:col>12</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>${anchorRow + 26}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>`
      + `<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="2" name="${escape(title)}"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>`
      + `<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic><a:graphicData uri="${NS.chart}">`
      + `<c:chart xmlns:c="${NS.chart}" xmlns:r="${NS.rel}" r:id="rId1"/></a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor></xdr:wsDr>`);
    zip.file('xl/worksheets/_rels/sheet1.xml.rels', relationships([['rId1', 'drawing', '../drawings/drawing1.xml']]));
    zip.file('xl/drawings/_rels/drawing1.xml.rels', relationships([['rId1', 'chart', '../charts/chart1.xml']]));
    zip.file('xl/workbook.xml', declaration + `<workbook xmlns="${NS.sheet}" xmlns:r="${NS.rel}"><bookViews><workbookView/></bookViews><sheets>`
      + '<sheet name="Datos" sheetId="1" r:id="rId1"/><sheet name="Información" sheetId="2" r:id="rId2"/></sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>');
    zip.file('xl/_rels/workbook.xml.rels', relationships([['rId1', 'worksheet', 'worksheets/sheet1.xml'], ['rId2', 'worksheet', 'worksheets/sheet2.xml'], ['rId3', 'styles', 'styles.xml']]));
    zip.file('xl/styles.xml', declaration + `<styleSheet xmlns="${NS.sheet}"><fonts count="2"><font><sz val="11"/><name val="Segoe UI"/></font><font><b/><sz val="11"/><name val="Segoe UI"/></font></fonts>`
      + '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
      + '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
      + '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
      + '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>');
    zip.file('_rels/.rels', relationships([['rId1', 'officeDocument', 'xl/workbook.xml']]));
    const overrides = [['/xl/workbook.xml', 'spreadsheetml.sheet.main'], ['/xl/styles.xml', 'spreadsheetml.styles'],
      ['/xl/worksheets/sheet1.xml', 'spreadsheetml.worksheet'], ['/xl/worksheets/sheet2.xml', 'spreadsheetml.worksheet'],
      ['/xl/drawings/drawing1.xml', 'drawing'], ['/xl/charts/chart1.xml', 'drawingml.chart']];
    zip.file('[Content_Types].xml', declaration + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      + '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
      + overrides.map(([part, type]) => `<Override PartName="${part}" ContentType="application/vnd.openxmlformats-officedocument.${type}+xml"/>`).join('') + '</Types>');
    return zip.generateAsync({type: 'blob', mimeType: MIME, compression: 'DEFLATE'});
  }

  async function exportChartExcel(chart, title, context = {}) {
    const blob = await buildChartWorkbook(chart, title, context);
    const name = String(title || 'grafico').replace(/[<>:"/\\|?*\u0000-\u001F]/g, '_').replace(/[. ]+$/g, '').slice(0, 160) || 'grafico';
    const link = root.document.createElement('a');
    const url = root.URL.createObjectURL(blob);
    link.href = url;
    link.download = `${name}_${String(context.as_of || new Date().toISOString().slice(0, 10)).replace(/[^0-9-]/g, '')}.xlsx`;
    root.document.body.appendChild(link);
    try { link.click(); } finally { link.remove(); root.setTimeout(() => root.URL.revokeObjectURL(url), 1000); }
    return blob;
  }
  root.buildChartWorkbook = buildChartWorkbook;
  root.exportChartExcel = exportChartExcel;
})(typeof window === 'undefined' ? globalThis : window);
