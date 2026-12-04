// Pull parseMoney straight out of the shipped app.js and test it.
const src=require('fs').readFileSync(require('path').join(__dirname,'../website/dist/app.js'),'utf8');
const code=src.slice(src.indexOf('const MONEY='), src.indexOf('\n}\n', src.indexOf('function parseMoney'))+2);
const parseMoney=new Function(code+';return parseMoney')();
const ok={ '100':10000,'100.5':10050,'100.50':10050,'0':0,'0.99':99,'1,234':123400,'1,234.56':123456,'1,234,567.89':123456789,'9999999.99':999999999,
 '$20':2000,'$ 20':2000,' 20 ':2000,'-20':-2000,'-$20.00':-2000,'$-20.00':-2000,'($20.00)':-2000,'(20)':-2000,'( $1,000 )':-100000,'007':700 };
const bad=['10-0','1-','--5','-(5)','(-5)','-$-5','(5','5)','((5))','1,00','1,0000',',100','100,','1,,000','0,500','12,34','1,234,5678','1.','.5','1.234','1..5',
 '1e3','1 000','20 00','$','-','()','','abc','$$20','20$','10000000','1,234,567,890','+20','2O','٣','１００','5-','1,000-'];
let fail=0;
for(const [t,want] of Object.entries(ok)){const got=parseMoney(t);if(got!==want&&!(Object.is(got,-0)&&want===0)){fail++;console.log('FAIL accept',JSON.stringify(t),'got',got,'want',want)}}
for(const t of bad){const got=parseMoney(t);if(got!==null){fail++;console.log('FAIL reject',JSON.stringify(t),'got',got)}}
console.log(`${Object.keys(ok).length} valid + ${bad.length} malformed inputs, ${fail} failures`);
process.exit(fail?1:0);
