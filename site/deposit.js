/* STEMEd+ Deposit: the form's logic. Mirrors stemed_deposit/lookup.py (DOI or citation -> card) and the checks in
 * check.py, so members see problems before they submit. The import itself is built again in Python by the workflow.
 * Works in the browser (window.Deposit) and in Node for tests (module.exports). Nothing here talks to KC Works. */
(function (root) {
  'use strict';
  var D = {};  // filled from deposit-data.json by Deposit.init(data)

  function init(data) { D = data; return api; }

  function unescapeHtml(s) {
    return String(s).replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
      .replace(/&#(\d+);/g, function (_, n) { return String.fromCharCode(+n); }).replace(/&amp;/g, '&');
  }

  function text(v) {
    if (Array.isArray(v)) v = v.length ? v[0] : '';
    v = String(v == null ? '' : v).replace(/<jats:title>[\s\S]*?<\/jats:title>/g, ' ');
    return unescapeHtml(v.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
  }

  function cleanDoi(s) {
    s = String(s || '').trim();
    try { s = decodeURIComponent(s); } catch (e) { /* keep as typed */ }
    s = s.replace(/^(https?:\/\/)?(dx\.)?doi\.org\//i, '').replace(/^doi:\s*/i, '');
    var m = s.match(/10\.\d{4,9}\/[^\s"<>]+/);
    return m ? m[0].replace(/[.,;)\]]+$/, '').toLowerCase() : '';
  }

  function isKcworksDoi(doi) { return cleanDoi(doi).indexOf(D.kcworks_prefix || '10.17613/') === 0; }

  function dateOf(csl) {
    var keys = ['issued', 'published-print', 'published-online', 'published', 'created'];
    for (var i = 0; i < keys.length; i++) {
      var parts = (((csl[keys[i]] || {})['date-parts']) || [[]])[0] || [];
      parts = parts.filter(function (p) { return p !== null && p !== ''; }).slice(0, 3).map(Number);
      if (parts.length && parts.every(function (n) { return !isNaN(n); })) {
        return parts.map(function (n, j) { return j === 0 ? ('000' + n).slice(-4) : ('0' + n).slice(-2); }).join('-');
      }
    }
    return '';
  }

  function people(list) {
    var out = [];
    (list || []).forEach(function (a) {
      var orcid = String(a.ORCID || a.orcid || '').replace(/^https?:\/\/orcid\.org\//, '').trim();
      if (a.family) out.push({ type: 'personal', family: text(a.family), given: text(a.given || ''), orcid: orcid });
      else if (a.literal || a.name) out.push({ type: 'organizational', name: text(a.literal || a.name), orcid: '' });
    });
    return out;
  }

  function licenceUrls(csl) {
    var found = [];
    (csl.license || []).forEach(function (x) {
      var url;
      if (x && typeof x === 'object') {
        if (String(x['content-version'] || '').toLowerCase() === 'tdm') return;
        url = x.URL || x.url || '';
      } else url = String(x);
      if (url && found.indexOf(url) < 0) found.push(url);
    });
    return found;
  }

  function resourceTypeFor(csl) {
    var kind = String(csl.type || '').toLowerCase(), genre = String(csl.genre || '').toLowerCase();
    if (kind === 'speech') return genre.indexOf('poster') >= 0 ? 'presentation-conferencePoster' : 'presentation';
    return (D.csl_types || {})[kind] || '';
  }

  function first(v) { return Array.isArray(v) ? (v.filter(Boolean)[0] || '') : (v || ''); }

  function cardFromCsl(csl, doi) {
    doi = cleanDoi(doi || csl.DOI || '');
    var authors = people(csl.author), editors = people(csl.editor);
    var title = text(csl.title), sub = text(csl.subtitle);
    if (sub && title.toLowerCase().indexOf(sub.toLowerCase()) < 0) title = title + ': ' + sub;
    var kind = resourceTypeFor(csl), container = text(csl['container-title']);
    var card = {
      doi: doi, resource_type: kind, title: title,
      creators: authors.length ? authors : editors.map(function (e) { e.role = 'editor'; return e; }),
      date: dateOf(csl), publisher: text(csl.publisher), description: text(csl.abstract),
      language: (D.languages || {})[String(csl.language || '').toLowerCase().slice(0, 2)] || '',
      licence_urls: licenceUrls(csl),
      keywords: (csl.subject || []).map(text).filter(Boolean).slice(0, 12),
      url: csl.URL || (doi ? 'https://doi.org/' + doi : ''), source: 'doi'
    };
    if (kind === 'textDocument-journalArticle') {
      card.journal = { title: container, volume: String(csl.volume || ''), issue: String(csl.issue || ''),
        pages: String(csl.page || ''), issn: first(csl.ISSN) };
    } else if (kind === 'textDocument-bookSection' || kind === 'textDocument-proceedingsPaper') {
      card.book = { title: container, pages: String(csl.page || ''), isbn: first(csl.ISBN), place: text(csl['publisher-place']) };
    }
    if ((kind === 'presentation' || kind === 'presentation-conferencePoster') && (csl.event || csl['event-title'])) {
      card.meeting = { title: text(csl['event-title'] || csl.event), place: text(csl['event-place']) };
    }
    return card;
  }

  function labelFor(item) {
    var names = (item.author || []).map(function (a) { return a.family || a.name || ''; }).filter(Boolean);
    var who = names.length === 1 ? names[0] : names.length === 2 ? names[0] + ' & ' + names[1] : names.length ? names[0] + ' et al.' : '';
    var year = dateOf(item).slice(0, 4);
    var bits = [(who || year) ? who + ' (' + year + ').' : '', text(item.title) + '.', text(item['container-title'])];
    return bits.filter(function (b) { return b.replace(/[. ]/g, ''); }).join(' ').trim();
  }

  function blankCard() {
    return { doi: '', resource_type: '', title: '', creators: [], date: '', publisher: '', description: '', language: '',
      licence_urls: [], keywords: [], url: '', source: 'blank' };
  }

  function roughCard(citation) {
    var t = String(citation || '').replace(/\s+/g, ' ').trim();
    var card = blankCard(); card.title = t; card.source = 'citation';
    var m = t.match(/^(.+?)\s*\(((?:19|20)\d{2})[a-z]?\)\.?\s*([^.?!]+[.?!]?)\s*(.*)$/);
    if (!m) { var y = t.match(/\b(19|20)\d{2}\b/); card.date = y ? y[0] : ''; return card; }
    card.date = m[2]; card.title = m[3].replace(/[. ]+$/, '');
    var parts = m[1].replace(/\bet al\.?/g, '').replace(/&/g, ',').replace(/ and /g, ',').split(',')
      .map(function (p) { return p.trim(); }).filter(Boolean);
    for (var i = 0; i < parts.length;) {
      var given = (i + 1 < parts.length && /^(([A-Z]\.?\s?-?)+|[A-Z][a-z]+( [A-Z]\.)*)$/.test(parts[i + 1])) ? parts[i + 1] : '';
      card.creators.push({ type: 'personal', family: parts[i], given: given, orcid: '' });
      i += given ? 2 : 1;
    }
    return card;
  }

  // ---- network (browser fetch, or a fake in tests) ----
  function getJson(fetcher, url, accept) {
    return fetcher(url, { headers: { Accept: accept || 'application/json' } }).then(function (r) {
      if (r.status === 404) { var e = new Error('not found'); e.status = 404; throw e; }
      if (!r.ok) { var e2 = new Error('status ' + r.status); e2.status = r.status; throw e2; }
      return r.json();
    });
  }

  /* The card for a DOI. Tries doi.org (CSL-JSON), then Crossref's API, then DataCite's. */
  function lookupDoi(doi, fetcher) {
    var bare = cleanDoi(doi);
    if (!bare) return Promise.reject(new Error("That doesn't look like a DOI. DOIs start with 10. (for example 10.1000/xyz123)."));
    var path = encodeURI(bare);
    var csl = 'application/vnd.citationstyles.csl+json';
    var notFound = 0;
    function miss(e) { if (e && e.status === 404) notFound++; }
    return getJson(fetcher, 'https://doi.org/' + path, csl)
      .catch(function (e) { miss(e); return getJson(fetcher, 'https://api.crossref.org/works/' + path).then(function (j) { return j.message; }); })
      .catch(function (e) { miss(e); return getJson(fetcher, 'https://api.datacite.org/dois/' + path, csl); })
      .then(function (record) { return cardFromCsl(record, bare); }, function (e) {
        miss(e);
        throw new Error(notFound >= 2 ? 'No record was found for DOI ' + bare + '. Check it for typos.'
          : 'The DOI services didn\u2019t answer for ' + bare + '. Try again in a minute, or fill in the card by hand.');
      });
  }

  /* Up to three Crossref matches for a citation, best first. A DOI inside the citation wins. */
  function searchCitation(citation, fetcher) {
    var inside = cleanDoi(citation);
    if (inside) return Promise.resolve([{ doi: inside, label: String(citation).trim(), score: null }]);
    var t = String(citation || '').replace(/\s+/g, ' ').trim();
    if (t.length < 15) return Promise.reject(new Error('Paste a fuller citation (authors, year and title) or a DOI.'));
    var url = 'https://api.crossref.org/works?rows=3&select=DOI,title,author,issued,container-title,type,score&query.bibliographic='
      + encodeURIComponent(t.slice(0, 1000));
    return getJson(fetcher, url).then(function (j) {
      return ((j.message || {}).items || []).filter(function (it) { return it.DOI && +it.score >= (D.min_score || 40); })
        .map(function (it) { return { doi: cleanDoi(it.DOI), label: labelFor(it), score: Math.round(it.score * 10) / 10 }; });
    }, function () { throw new Error('Crossref didn\u2019t answer. Try again in a minute, or fill in the card by hand.'); });
  }

  function driveFolderId(link) {
    var s = String(link || '').trim();
    var m = s.match(/\/folders\/([A-Za-z0-9_-]{10,})/) || s.match(/[?&]id=([A-Za-z0-9_-]{10,})/);
    return m ? m[1] : (/^[A-Za-z0-9_-]{20,}$/.test(s) ? s : '');
  }

  /* Files in a public Drive folder: [{id, name, size}]. Needs the site's Drive API key. */
  function listDriveFiles(folderId, key, fetcher) {
    var files = [];
    function page(token) {
      var url = 'https://www.googleapis.com/drive/v3/files?pageSize=200&fields=nextPageToken,files(id,name,size,mimeType)'
        + '&q=' + encodeURIComponent("'" + folderId + "' in parents and trashed = false") + '&key=' + encodeURIComponent(key)
        + (token ? '&pageToken=' + encodeURIComponent(token) : '');
      return getJson(fetcher, url).then(function (j) {
        (j.files || []).forEach(function (f) {
          if (f.mimeType === 'application/vnd.google-apps.folder') return;
          files.push({ id: f.id, name: f.name, size: +f.size || 0, google_doc: /^application\/vnd\.google-apps\./.test(f.mimeType) });
        });
        return j.nextPageToken ? page(j.nextPageToken) : files;
      });
    }
    return page('').catch(function (e) {
      throw new Error(e && (e.status === 404 || e.status === 403)
        ? 'That folder couldn\u2019t be opened. In Google Drive, choose Share, set General access to \u201cAnyone with the link\u201d, and try again.'
        : 'Google Drive didn\u2019t answer. Try again in a minute.');
    });
  }

  function normUrl(u) {
    return String(u || '').trim().toLowerCase().replace(/^https?:\/\/(www\.)?/, '')
      .replace(/(legalcode|deed\.[a-z-]+)(\.[a-z]+)?$/, '').replace(/\/+$/, '');
  }

  function licenceId(urlsOrId) {
    var items = Array.isArray(urlsOrId) ? urlsOrId : [urlsOrId];
    var lic = D.licences || [];
    for (var i = 0; i < items.length; i++) {
      var it = String(items[i] || '').trim();
      for (var j = 0; j < lic.length; j++) {
        if (lic[j].id === it.toLowerCase() || (lic[j].url && normUrl(lic[j].url) === normUrl(it))) return lic[j].id;
      }
    }
    return '';
  }

  function typeKnown(id) { return (D.resource_types || []).some(function (t) { return t.id === id; }); }

  /* What must be fixed on a card before it can be submitted ([] when it's ready). Mirrors check.problems. */
  function problems(card) {
    var out = [];
    if (!card.title) out.push('Add a title.');
    else if (card.title.length > (D.max_title || 380)) out.push('Shorten the title to ' + (D.max_title || 380) + ' characters or fewer.');
    if (!card.resource_type) out.push('Choose what kind of work this is.');
    else if (!typeKnown(card.resource_type)) out.push('Choose a kind of work from the list.');
    if (!(card.creators || []).length) out.push('Add at least one author or creator.');
    (card.creators || []).forEach(function (p, i) {
      if (p.type === 'organizational' ? !p.name : !p.family) out.push('Author ' + (i + 1) + ' needs a family name (or an organization\u2019s name).');
    });
    if (!card.date) out.push('Add the date it was published or shared (a year is enough).');
    else if (!/^\d{4}(-\d{2}(-\d{2})?)?$/.test(card.date)) out.push('Write the date as a year, year-month or year-month-day (for example 2024-05).');
    if (card.resource_type === 'textDocument-journalArticle' && !((card.journal || {}).title)) out.push('Add the journal\u2019s name.');
    if (card.doi && isKcworksDoi(card.doi)) out.push('This is already a KC Works record. Ask for it to be added to the STEMEd+ Library instead of depositing it again.');
    if (!card.link_only && !(card.files || []).length) out.push('Attach a file from your folder, or mark this work as a link only.');
    return out;
  }

  function batchProblems(cards) {
    var out = [], dois = {}, names = {};
    cards.forEach(function (c, i) {
      var n = i + 1;
      if (c.doi) { if (dois[c.doi]) out.push('Works ' + dois[c.doi] + ' and ' + n + ' are the same work.'); else dois[c.doi] = n; }
      (c.files || []).forEach(function (f) {
        if (names[f.name]) out.push('Works ' + names[f.name] + ' and ' + n + ' both use ' + f.name + '. Each file goes with one work.');
        else names[f.name] = n;
      });
    });
    return out;
  }

  /* What the form sends: who is depositing, the folder, and the checked cards. */
  function submission(owner, folderLink, cards) {
    return {
      format: 'stemed-deposit/1',
      owner: { full_name: owner.full_name.trim(), email: owner.email.trim(), kc_username: (owner.kc_username || '').trim(),
        orcid: (owner.orcid || '').trim() },
      drive_folder: driveFolderId(folderLink),
      works: cards.map(function (c) {
        var w = JSON.parse(JSON.stringify(c));
        w.licence = w.licence || licenceId(w.licence_urls || []);
        w.files = (w.files || []).map(function (f) { return { name: f.name, size: f.size, drive_id: f.id }; });
        delete w._id; delete w._matches;
        return w;
      })
    };
  }

  var api = { init: init, text: text, cleanDoi: cleanDoi, isKcworksDoi: isKcworksDoi, cardFromCsl: cardFromCsl,
    labelFor: labelFor, blankCard: blankCard, roughCard: roughCard, lookupDoi: lookupDoi, searchCitation: searchCitation,
    driveFolderId: driveFolderId, listDriveFiles: listDriveFiles, licenceId: licenceId, problems: problems,
    batchProblems: batchProblems, submission: submission, resourceTypeFor: resourceTypeFor };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Deposit = api;
})(this);
