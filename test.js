const assert=require('node:assert/strict')
const fs=require('node:fs')
global.window=global
global.location={protocol:'file:'}
const fields={}
global.document={getElementById(id){return fields[id]??=global[id]={value:'',style:{},showModal(){},close(){}}}}
const html=fs.readFileSync('index.html','utf8')
for(let m of html.matchAll(/\bid="?(\w+)/g))document.getElementById(m[1])
eval(html.split('<script>')[1].split('</script>')[0].replace(/start\(\)\s*$/,'')+`
render()
assert.equal(rows.length,98)
assert.equal(groups.length,4)
profile(0)
assert(content.innerHTML.includes('31%'))
for(current=1;current<=11;current++)draw()
current=2;draw();$('query').value='Эдийн засаг';archive();assert.equal(filtered.length,25)
period.value='2027-02';platform.value='Facebook';render()
assert(rows.length&&rows.every(r=>r[2].startsWith(period.value)&&r[1]===platform.value))
let ad=['Тест','Facebook','2027-01-01',9100,'https://example.org/a']
assert.throws(()=>loadData([ad,ad]))
assert.throws(()=>loadData([[...ad.slice(0,4),'javascript:1']]))
assert.throws(()=>loadData([[...ad.slice(0,3),-1,ad[4]]]))
loadData([ad]);assert.equal(sum(rows),9100);assert.equal(poll,null)
validatePoll({org:'Тест',url:ad[4],date:'2027-02-01',previous:'2027-01-01',size:100,results:[['Тест',20,25]]})
const metrics=analyse([[0,0,0,1200,0,0,0,1000,10,5,5],[0,0,0,600],[0,0,0,400,0,0,0,0,0,0,0]])
assert.equal(metrics.cpm,1200);assert.equal(metrics.rate,2);assert.equal(metrics.cpe,60);assert.equal(metrics.median,600);assert.equal(metrics.complete,1);assert.equal(analyse([]).rate,null)
current=10;draw();$('dayInput').value='2027-01-01';assert.equal(dayResult().total,9100);assert.equal(dayResult().change,null)
const check=['2027-02-01','test','Баримт дутуу','test','https://example.org/a','https://example.org/b'];loadData({ads:[],checks:[check]});current=9;draw();assert($('factsList').innerHTML.includes('test'))
console.log('Dashboard checks passed')
`)
const runCSV=html.slice(html.indexOf('const csvColumns='),html.indexOf('function upload()'))
const parseCSV=eval(runCSV+';parseAdsCSV')
const header='candidate,platform,date,amount_mnt,url'
assert.equal(parseCSV(header+'\r\n"Нэр, А",Facebook,2027-02-01,1234,https://example.org')[0][0],'Нэр, А')
assert.throws(()=>parseCSV(header+'\nА,TikTok,2027-01-01,1e5,https://example.org'))
assert.throws(()=>parseCSV(header+'\nА,TikTok,2027-01-01,10'))
