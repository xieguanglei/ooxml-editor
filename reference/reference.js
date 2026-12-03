export function startReference(data, dataBase) {
  const labels = {strict:"Strict", transitional:"Transitional", opc:"OPC"};
  const categories = {elements:"元素", attributes:"属性", types:"类型", groups:"元素组", attribute_groups:"属性组"};
  const controls = Object.fromEntries(["query","profile","category","layout","home","results","match-count","entry","examples","trail"].map(id => [id, document.getElementById(id)]));
  const catalogs = {};

  function node(tag, text, className) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
  }
  function names(name) {
    if (!name.startsWith("{")) return ["", name];
    const end = name.indexOf("}");
    return [name.slice(1, end), name.slice(end + 1)];
  }
  function display(profile, name) {
    const [uri, local] = names(name);
    return (uri ? catalogs[profile].reverse.get(uri) + ":" : "") + local;
  }
  function typeName(profile, key) {
    const type = data.profiles[profile].types[key];
    return type?.name ? display(profile, type.name) : "匿名类型";
  }
  function push(map, key, value) {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  }
  for (const [profile, p] of Object.entries(data.profiles)) {
    const catalog = catalogs[profile] = {
      reverse: new Map(Object.entries(p.prefixes).map(([alias, uri]) => [uri, alias])),
      from: new Map(), to: new Map(), wildcard: new Map(), entries: {},
    };
    for (const edge of p.edges) {
      push(catalog.from, edge[0], edge);
      push(catalog.to, edge[1], edge);
    }
    for (const site of p.wildcard_sites) push(catalog.wildcard, site[0], site);
    for (const category of Object.keys(categories)) {
      catalog.entries[category] = Object.entries(p[category]).filter(([, record]) => record.name);
    }
  }

  function searchStep(query, profile, category, picked = "", pickedProfile = "") {
    const validCategory = Object.hasOwn(categories, category) ? category : "elements";
    return {
      query: query.trim(),
      profile: Object.hasOwn(labels, profile) ? profile : "all",
      category: query.trimStart().startsWith("@") && validCategory === "elements" ? "attributes" : validCategory,
      picked,
      pickedProfile: Object.hasOwn(labels, pickedProfile) ? pickedProfile : "",
    };
  }
  function state() {
    const params = new URLSearchParams(location.hash.slice(1));
    const profiles = params.getAll("profile");
    const categories = params.getAll("category");
    const picks = params.getAll("pick");
    const pickedProfiles = params.getAll("pickProfile");
    const trail = params.getAll("q").map((query, i) =>
      searchStep(query, profiles[i], categories[i], picks[i], pickedProfiles[i])).filter(step => step.query);
    const current = trail.at(-1) ?? searchStep("", profiles[0], categories[0]);
    return { trail, current };
  }
  function trailHash(trail, empty = searchStep("")) {
    const params = new URLSearchParams();
    const hasPicks = trail.some(step => step.picked);
    for (const { query, profile, category, picked, pickedProfile } of trail) {
      params.append("q", query);
      params.append("profile", profile);
      params.append("category", category);
      if (hasPicks) {
        params.append("pick", picked);
        params.append("pickProfile", pickedProfile);
      }
    }
    if (!trail.length) {
      if (empty.profile !== "all") params.set("profile", empty.profile);
      if (empty.category !== "elements") params.set("category", empty.category);
    }
    return params.toString();
  }
  function navigate(trail, empty) {
    const next = trailHash(trail, empty);
    if (location.hash.slice(1) === next) {
      render();
      return;
    }
    location.hash = next;
    window.scrollTo(0, 0);
  }
  function pushStep(step) {
    navigate([...state().trail, step]);
  }
  function pickedRecord({ category, picked, pickedProfile }) {
    const records = data.profiles[pickedProfile]?.[category];
    return records && Object.hasOwn(records, picked) ? records[picked] : undefined;
  }
  function renderTrail(trail) {
    const nav = controls.trail;
    const list = nav.querySelector("ol");
    list.replaceChildren();
    nav.hidden = !trail.length;
    for (const [i, step] of trail.entries()) {
      const item = node("li");
      if (i) {
        const separator = node("span", "›");
        separator.setAttribute("aria-hidden", "true");
        item.append(separator);
      }
      const record = pickedRecord(step);
      const label = record?.name ? display(step.pickedProfile, record.name) : step.query;
      if (i === trail.length - 1) {
        const current = node("span", label);
        current.setAttribute("aria-current", "page");
        item.append(current);
      } else {
        const link = node("a", label);
        link.href = "#" + trailHash(trail.slice(0, i + 1));
        item.append(link);
      }
      list.append(item);
    }
    nav.scrollLeft = nav.scrollWidth;
  }
  function jump(profile, category, id, title) {
    const record = data.profiles[profile][category][id];
    if (!record?.name && category !== "types") return node("span", title);
    const search = record.name ? display(profile, record.name) : "匿名类型";
    const button = node("button", title || search, "chip");
    button.type = "button";
    button.onclick = () => pushStep(searchStep(search, profile, category, id, profile));
    return button;
  }
  function source(profile, loc) {
    if (!loc) return node("span");
    const file = data.profiles[profile].files[loc[0]];
    const label = loc[0] + (loc[1] ? ":" + loc[1] : "");
    const el = node("span", undefined, "source");
    if (!file) {
      el.textContent = label;
      return el;
    }
    const anchor = node("a", label);
    anchor.href = dataBase + file.path;
    anchor.target = "_blank";
    anchor.rel = "noopener";
    el.append(anchor);
    return el;
  }
  function cell(item) {
    const td = node("td");
    if (item instanceof Node) td.append(item);
    else if (item !== undefined && item !== null) td.textContent = item;
    return td;
  }
  function table(headers, rows) {
    const wrapper = node("div", undefined, "table");
    const result = node("table");
    const head = result.createTHead().insertRow();
    for (const header of headers) head.append(node("th", header));
    const body = result.createTBody();
    for (const cells of rows) body.insertRow().append(...cells.map(cell));
    wrapper.append(result);
    return wrapper;
  }
  function section(parent, title) {
    const body = node("section", undefined, "section");
    body.append(node("h3", title));
    parent.append(body);
    return body;
  }
  function fold(parent, title) {
    const body = node("details");
    body.append(node("summary", title));
    parent.append(body);
    return body;
  }
  function wildcardMatches(wildcard, target) {
    if (wildcard.namespace === "##any") return true;
    if (wildcard.namespace === "##other") return target !== "" && target !== wildcard.target_namespace;
    return wildcard.namespace.split(/\s+/).some(token =>
      (token === "##local" ? "" : token === "##targetNamespace" ? wildcard.target_namespace : token) === target);
  }
  function find(profile, category, query) {
    const p = data.profiles[profile];
    const c = catalogs[profile];
    const parts = (query.match(/(?:\{[^}]*\}[^/\s]+|[^/\s]+)/g) || []).filter(Boolean);
    if (category === "elements" && parts.length > 1) {
      const same = (record, token) => record.name === token
        || display(profile, record.name) === token || names(record.name)[1] === token;
      let current = new Set(c.entries.elements.filter(([, e]) => same(e, parts[0])).map(([id]) => id));
      for (const part of parts.slice(1)) {
        const next = new Set();
        for (const id of current) {
          for (const [, child] of c.from.get(id) || []) {
            if (same(p.elements[child], part)) next.add(child);
          }
          for (const [, , wildcard] of c.wildcard.get(id) || []) {
            for (const [child, record] of c.entries.elements) {
              if (record.global && record.abstract !== "true" && record.abstract !== "1" && same(record, part)
                  && wildcardMatches(wildcard, names(record.name)[0])) next.add(child);
            }
          }
        }
        current = next;
      }
      return [...current].map(id => ({profile,id,record:p.elements[id],rank:0}));
    }
    const q = query.replace(/^@/, "");
    const matches = [];
    for (const [id, record] of c.entries[category]) {
      const qualified = display(profile, record.name);
      const local = names(record.name)[1];
      let rank = -1;
      if ([record.name, qualified, local].includes(q)) rank = 0;
      else if ([qualified, local].some(s => s.toLowerCase().startsWith(q.toLowerCase()))) rank = 1;
      else if ([qualified, local].some(s => s.toLowerCase().includes(q.toLowerCase()))) rank = 2;
      if (rank >= 0) matches.push({profile,id,record,rank});
    }
    return matches;
  }
  function attributes(profile, type, parent) {
    const p = data.profiles[profile];
    const uses = [...(type.attributes || []), ...(type.prohibited_attributes || [])];
    if (uses.length) {
      parent.append(table(["属性","用法","类型","XSD 值约束","出处"], uses.map(use => {
        const a = p.attributes[use.attribute];
        return [jump(profile,"attributes",use.attribute), use.use, jump(profile,"types",a.type),
          valueConstraint({...a,...use}), source(profile,use.source)];
      })));
    } else parent.append(node("p","没有显式属性。","muted"));
    for (const w of type.wildcards || []) {
      const row = node("p","anyAttribute · " + w.namespace + " · " + w.process + " ","muted");
      row.append(source(profile,w.source)); parent.append(row);
    }
  }
  function valueConstraint(item) {
    return item.fixed !== undefined ? "fixed = " + JSON.stringify(item.fixed)
      : item.default !== undefined ? "default = " + JSON.stringify(item.default) : "—";
  }
  function range(p) {
    return p.min + "…" + (p.max === null ? "∞" : p.max);
  }
  function modelTree(profile, model) {
    const p = data.profiles[profile];
    const li = node("li");
    const tag = model.kind;
    if (tag === "element") li.append(jump(profile,"elements",model.element));
    else if (tag === "group") li.append(jump(profile,"groups",model.group));
    else li.append(node("code",tag));
    li.append(node("span","  [" + range(model) + "]", "muted"));
    if (tag === "any") li.append(node("span"," · " + model.namespace + " · " + model.process,"muted"));
    const loc = source(profile,model.source);
    loc.classList.add("model-source");
    li.append(loc);
    if (tag === "element" && p.substitutions[model.element]) {
      const alternatives = p.substitutions[model.element].filter(id => id !== model.element);
      if (alternatives.length) {
        const list = fold(li,"替代组 · " + alternatives.length);
        const links = node("div",undefined,"links");
        for (const id of alternatives) links.append(jump(profile,"elements",id));
        list.append(links);
      }
    } else if (tag === "any") {
      const matches = catalogs[profile].entries.elements.filter(([,e]) =>
        e.global && e.abstract !== "true" && e.abstract !== "1" && wildcardMatches(model,names(e.name)[0]));
      if (matches.length) {
        const list = fold(li,"本体系中命名空间匹配的全局声明 · " + matches.length);
        const links = node("div",undefined,"links");
        for (const [id] of matches) links.append(jump(profile,"elements",id));
        list.append(links);
      }
    }
    const children = tag === "group" ? [p.groups[model.group].model] : model.children;
    if (children?.length) {
      const list = node("ul",undefined,"model");
      for (const child of children) if (child) list.append(modelTree(profile,child));
      li.append(list);
    }
    return li;
  }
  function contentModel(profile, model, parent, open = false) {
    if (!model) return;
    const details = fold(parent,"XSD 内容模型和出现次数");
    details.open = open;
    const tree = node("ul",undefined,"model");
    tree.append(modelTree(profile,model));
    details.append(tree);
  }
  function edges(profile, body, rows, direction) {
    const p = data.profiles[profile];
    const parent = direction === "parents";
    const selected = new Map();
    for (const [a,b,type] of rows) {
      const id = parent ? a : b;
      if (!selected.has(id)) selected.set(id,{id, types:new Set()});
      selected.get(id).types.add(type);
    }
    const items = [...selected.values()].sort((a,b) => display(profile,p.elements[a.id].name)
      .localeCompare(display(profile,p.elements[b.id].name)));
    if (items.length === 0) {
      body.append(node("p",parent ? "没有显式父元素声明。" : "没有显式直属子元素。","muted"));
      return;
    }
    if (parent) {
      body.append(table(["父元素","父元素采用的类型","父元素出处"], items.map(item => [
        jump(profile,"elements",item.id),
        [...item.types].map(type => typeName(profile,type) + (type !== p.elements[item.id].type ? " (xsi:type)" : "")).join("、"),
        source(profile,p.elements[item.id].source),
      ])));
    } else {
      body.append(table(["子元素","声明类型","声明出处"], items.map(item => [
        jump(profile,"elements",item.id), jump(profile,"types",p.elements[item.id].type), source(profile,p.elements[item.id].source),
      ])));
    }
  }
  function typeDetails(profile, type, parent) {
    const details = [];
    for (const key of ["base","item_type"]) {
      if (type[key]) details.push([key === "base" ? "基类型" : "列表项类型", jump(profile,"types",type[key])]);
    }
    for (const key of ["members","inline_types"]) {
      if (type[key]?.length) {
        const links = node("div",undefined,"links");
        for (const id of type[key]) links.append(jump(profile,"types",id));
        details.push([key === "members" ? "联合成员" : "内联类型",links]);
      }
    }
    if (type.derivation) details.unshift(["派生方式",type.derivation]);
    if (type.mixed || type.text) details.push(["字符内容",type.mixed ? "mixed" : "simpleContent"]);
    if (details.length) parent.append(table(["定义","值"],details));
    if (type.facets?.length) parent.append(table(["限制","值","出处"],
      type.facets.map(f => [f.kind, f.value, source(profile,f.source)])));
  }
  function showElement(profile, id, record, entry) {
    const p = data.profiles[profile];
    const c = catalogs[profile];
    const types = [record.type, ...(record.derived_types || [])];
    const control = node("select");
    control.setAttribute("aria-label","用于查看结构的类型");
    for (const [index,key] of types.entries()) {
      const option = node("option",typeName(profile,key) + (index ? " · xsi:type" : " · 声明类型"));
      option.value = key;
      control.append(option);
    }
    const slot = node("div");
    const info = node("div",undefined,"meta");
    info.append(control);
    entry.append(info,slot);
    const flags = Object.entries(record).filter(([key]) => ["nillable","abstract","block","final"].includes(key));
    if (flags.length || record.default !== undefined || record.fixed !== undefined) {
      const values = flags.map(([key,value]) => key + " = " + value);
      if (valueConstraint(record) !== "—") values.push(valueConstraint(record));
      entry.append(node("p", values.join(" · "), "muted"));
    }
    const renderType = () => {
      const key = control.value;
      const type = p.types[key];
      slot.replaceChildren();
      const childBody = section(slot,"直属子元素");
      edges(profile,childBody,(c.from.get(id) || []).filter(row => row[2] === key),"children");
      contentModel(profile,type.model,childBody);
      if ((c.wildcard.get(id) || []).some(site => site[1] === key)) {
        childBody.append(node("p","此类型含通配符。展开内容模型可查看其命名空间和处理模式。","muted"));
      }
      const attrs = section(slot,"属性");
      attributes(profile,type,attrs);
      const definition = fold(attrs,"类型定义与限制");
      definition.append(jump(profile,"types",key));
      typeDetails(profile,type,definition);
    };
    control.onchange = renderType;
    renderType();
    const parents = section(entry,"反查直属父元素");
    edges(profile,parents,c.to.get(id) || [],"parents");
    if (record.global && record.abstract !== "true" && record.abstract !== "1") {
      const wildcardParents = p.wildcard_sites.filter(([, , w]) => wildcardMatches(w,names(record.name)[0]));
      if (wildcardParents.length) {
        const extra = fold(parents,"通配符父元素 · 命名空间匹配");
        const unique = new Map(wildcardParents.map(site => [site[0] + "|" + site[1] + "|" + site[2].namespace,site]));
        extra.append(table(["父元素","父类型","通配符","出处"],[...unique.values()].map(([parent,type,w]) =>
          [jump(profile,"elements",parent),typeName(profile,type),w.namespace + " · " + w.process,source(profile,w.source)])));
      }
    }
  }
  function showEntry(item, category) {
    const {profile,id,record} = item;
    const entry = controls.entry;
    entry.replaceChildren();
    entry.append(node("h2",record.name ? display(profile,record.name) : "匿名类型","mono"));
    const metadata = node("div",undefined,"meta");
    metadata.append(node("span",labels[profile] + " · " + categories[category],"tag"),source(profile,record.source));
    if (record.global !== undefined) metadata.append(node("span",record.global ? "全局声明" : "局部声明","muted"));
    entry.append(metadata);
    if (record.name) {
      const [uri] = names(record.name);
      if (uri) entry.append(node("p",uri,"muted mono"));
    }
    if (category === "elements") showElement(profile,id,record,entry);
    if (category === "types") {
      typeDetails(profile,record,entry);
      contentModel(profile,record.model,entry,true);
      if (record.kind === "complexType") attributes(profile,record,section(entry,"属性"));
      const users = Object.entries(data.profiles[profile].elements).filter(([,el]) => el.type === id);
      if (users.length) {
        const uses = section(entry,"采用此类型的元素");
        uses.append(table(["元素","出处"],users.map(([key,el]) =>
          [jump(profile,"elements",key),source(profile,el.source)])));
      }
    }
    if (category === "groups") contentModel(profile,record.model,entry,true);
    if (category === "attribute_groups") attributes(profile,record,entry);
    if (category === "attributes") {
      const details = section(entry,"定义");
      details.append(table(["类型","XSD 值约束"],[[jump(profile,"types",record.type),valueConstraint(record)]]));
      const p = data.profiles[profile];
      const users = Object.entries(p.types).flatMap(([key,type]) => [...(type.attributes || []), ...(type.prohibited_attributes || [])]
        .filter(use => use.attribute === id).map(use => [jump(profile,"types",key),use.use,source(profile,use.source)]));
      if (users.length) section(entry,"使用此属性声明的类型").append(table(["类型","用法","出处"],users));
    }
  }
  function render() {
    const { trail, current } = state();
    renderTrail(trail);
    controls.query.value = current.query;
    controls.profile.value = current.profile;
    controls.category.value = current.category;
    const query = current.query;
    controls.home.hidden = Boolean(query);
    controls.layout.hidden = !query;
    if (!query) return;
    const profiles = current.profile === "all" ? Object.keys(labels) : [current.profile];
    const all = profiles.flatMap(profile => find(profile,current.category,query));
    const precise = all.filter(item => item.rank === 0);
    const matches = (precise.length ? precise : all).sort((a,b) => a.rank - b.rank
      || display(a.profile,a.record.name).localeCompare(display(b.profile,b.record.name))
      || profiles.indexOf(a.profile) - profiles.indexOf(b.profile));
    if (current.picked && current.pickedProfile && profiles.includes(current.pickedProfile)) {
      const record = pickedRecord(current);
      if (record && !matches.some(item => item.id === current.picked && item.profile === current.pickedProfile)) {
        matches.unshift({profile:current.pickedProfile,id:current.picked,record,rank:0});
      }
    }
    controls["match-count"].textContent = matches.length + " 条匹配声明";
    controls.results.replaceChildren();
    controls.entry.replaceChildren();
    if (!matches.length) {
      controls.entry.append(node("p","没有找到匹配项。可尝试局部名、标准前缀或其他体系。","empty"));
      return;
    }
    const chosen = matches.find(item => item.id === current.picked && item.profile === current.pickedProfile) || matches[0];
    let shown = 0;
    const more = node("button","显示更多","chip");
    const appendPage = () => {
      more.remove();
      for (const item of matches.slice(shown,shown + 80)) {
        const {profile,id,record} = item;
        const button = node("button",undefined,item === chosen ? "result selected" : "result");
        if (item === chosen) button.setAttribute("aria-current","true");
        button.append(node("strong",record.name ? display(profile,record.name) : "匿名类型"));
        const p = data.profiles[profile];
        const parentNames = current.category === "elements" ? [...new Set((catalogs[profile].to.get(id) || [])
          .map(edge => display(profile,p.elements[edge[0]].name)))].slice(0,4) : [];
        const subtitle = [labels[profile], record.type ? typeName(profile,record.type) : record.kind,
          ...parentNames.length ? ["父元素 " + parentNames.join("、")] : [],
          ...record.source ? [record.source.join(":")] : []];
        button.append(node("small",subtitle.filter(Boolean).join(" · ")));
        if (item !== chosen) {
          button.onclick = () => pushStep(searchStep(query, current.profile, current.category, id, profile));
        }
        controls.results.append(button);
      }
      shown += 80;
      if (shown < matches.length) controls.results.append(more);
    };
    more.onclick = appendPage;
    do {
      appendPage();
    } while (shown <= matches.indexOf(chosen));
    showEntry(chosen,current.category);
  }
  for (const query of ["w:document","s:workbook","s:worksheet","p:presentation","p:sld","a:theme","ct:Types","pr:Relationships"]) {
    const example = node("button",query,"chip");
    example.type = "button";
    example.onclick = () => pushStep(searchStep(query));
    controls.examples.append(example);
  }
  controls.examples.hidden = false;
  const home = controls.home;
  home.append(node("h2","按名称或上下文查找"));
  home.append(node("p","输入局部名、带前缀的名称或元素路径。词条提供直属子元素、反向父元素、属性、内容模型和 XSD 出处。"));
  const sources = node("a", "来源清单");
  sources.href = dataBase + "sources.json";
  home.append(sources);
  home.append(table(["体系","Ecma 官方 XSD","元素声明","显式直属关系"],Object.entries(labels).map(([profile,label]) => {
    const p = data.profiles[profile];
    return [label,Object.values(p.files).filter(file => file.part).length,Object.keys(p.elements).length,p.edges.length];
  })));
  const notes = fold(home,"发布包和编译诊断");
  const releaseRows = data.releases.map(release => {
    const link = node("a",release.archive);
    link.href = release.url;
    return ["Part " + release.part,release.xsd_count,link];
  });
  notes.append(table(["标准分册","包内 XSD","官方 ZIP"],releaseRows));
  notes.append(node("p","Part 3 发布包提供 PDF。此处的内容模型和出现次数来自 XSD。","muted"));
  for (const [profile,p] of Object.entries(data.profiles)) {
    const records = Object.values(p.compile_failures).flat();
    if (!records.length) continue;
    const unique = new Map(records.map(item => [item.file + ":" + item.line + ":" + item.message,item]));
    notes.append(table(["体系","XSD 出处","诊断"],[...unique.values()].map(item =>
      [labels[profile],source(profile,[item.file,item.line]),item.message])));
  }
  document.getElementById("search").onsubmit = event => {
    event.preventDefault();
    const step = searchStep(controls.query.value, controls.profile.value, controls.category.value);
    navigate(step.query ? [step] : [], step);
  };
  for (const key of ["profile","category"]) controls[key].onchange = () => {
    const { trail, current } = state();
    const step = searchStep(controls.query.value, controls.profile.value, controls.category.value);
    const prefix = step.query === current.query ? trail.slice(0, -1) : [];
    navigate(step.query ? [...prefix, step] : [], step);
  };
  window.addEventListener("hashchange", render);
  document.getElementById("status").hidden = true;
  document.getElementById("search").hidden = false;
  render();
}
