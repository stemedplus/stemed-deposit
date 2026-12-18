// Prints, as JSON, what the page's deposit.js makes of each fixture, for test_page.py to compare with Python.
// Usage: node tests/page_cards.js DATA_JSON FIXTURE_DIR
const fs = require('fs');
const path = require('path');
const D = require('../site/deposit.js');
const [dataPath, dir] = process.argv.slice(2);
D.init(JSON.parse(fs.readFileSync(dataPath, 'utf8')));
const out = { cards: {}, rough: {}, labels: {}, problems: {}, licence: {}, folder: {} };
for (const name of ['crossref_article.json', 'crossref_chapter.json', 'datacite_dataset.json']) {
  out.cards[name] = D.cardFromCsl(JSON.parse(fs.readFileSync(path.join(dir, name), 'utf8')));
}
const search = JSON.parse(fs.readFileSync(path.join(dir, 'crossref_search.json'), 'utf8'));
out.labels = search.message.items.map(D.labelFor);
for (const c of ['Ruiz, A., & Kowalski, B. (2022). Love for ice cream across seasons. Poster, NARST.',
                 'Ice cream lesson plans for grade 5, shared at our 2021 workshop']) out.rough[c] = D.roughCard(c);
out.problems.blank = D.problems(D.blankCard());
out.problems.kc = D.problems(Object.assign(D.blankCard(), { doi: '10.17613/abc', title: 'T', resource_type: 'dataset', date: '2024',
  creators: [{ type: 'personal', family: 'Ruiz', given: 'A' }], link_only: true }));
out.licence = ['https://creativecommons.org/licenses/by-nc/4.0/deed.en', 'CC-BY-4.0', 'https://www.elsevier.com/tdm/userlicense/1.0/'].map(D.licenceId);
out.folder = ['https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz?usp=sharing',
              'https://drive.google.com/open?id=1AbCdEfGhIjKlMnOpQrStUvWxYz', 'not a link'].map(D.driveFolderId);
process.stdout.write(JSON.stringify(out));
