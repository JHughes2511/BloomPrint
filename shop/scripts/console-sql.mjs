// Writes db/console-setup.sql: schema.sql + seed.sql with comments removed and one statement per line,
// for pasting into the Cloudflare D1 dashboard Console (which does not handle the commented files).
import fs from 'node:fs';
function strip(sql){let out='',q=false;for(let i=0;i<sql.length;i++){const c=sql[i];if(c==="'"){q=!q;out+=c;continue}
 if(!q&&c==='-'&&sql[i+1]==='-'){while(i<sql.length&&sql[i]!=='\n')i++;out+='\n';continue}
 if(!q&&c==='\n'){out+=' ';continue} out+=c}return out}
function stmts(sql){const s=strip(sql);const r=[];let cur='',q=false;for(const c of s){cur+=c;if(c==="'")q=!q;if(c===';'&&!q){r.push(cur.replace(/\s+/g,' ').trim());cur=''}}
 if(cur.trim())r.push(cur.trim());return r.filter(x=>x!==';')}
const all=[...stmts(fs.readFileSync('db/schema.sql','utf8')),...stmts(fs.readFileSync('db/seed.sql','utf8'))];
fs.writeFileSync('db/console-setup.sql',all.join('\n')+'\n');console.log(all.length,'statements');
