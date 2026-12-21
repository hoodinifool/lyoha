const fs = require('node:fs');
process.chdir(__dirname);
const src = fs.readFileSync('demo.html', 'utf8');
const png = 'data:image/png;base64,' + fs.readFileSync('concepts-01.png').toString('base64');
fs.writeFileSync('lyoha-v2.html', src.replaceAll("concepts-01.png", png));
