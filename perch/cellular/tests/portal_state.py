"""Host-side checks of the actual preview state implementation. Needs a C++17 compiler."""
import json, os, subprocess, pathlib, tempfile, shutil
root=pathlib.Path(__file__).resolve().parents[1]
mock="""
#pragma once
#include <cstdlib>
using esp_err_t=int;
using StaticSemaphore_t=int;
using SemaphoreHandle_t=int*;
static long long fake_time=1000000;
inline auto esp_timer_get_time(){return fake_time;}
inline unsigned esp_random(){return 0xabcdef00;}
inline auto xSemaphoreCreateMutexStatic(int *p){return p;}
inline void xSemaphoreTake(int*,int){}
inline void xSemaphoreGive(int*){}
constexpr int portMAX_DELAY=0, MALLOC_CAP_8BIT=1, MALLOC_CAP_SPIRAM=2;
inline auto heap_caps_malloc(size_t n,int){return malloc(n);}
inline auto heap_caps_realloc(void *p,size_t n,int){return realloc(p,n);}
"""
body=r"""
#include "sightings.cpp"
#include <cassert>
int main(){
    char json[statusSize], line[84];
    preview_init();
    assert(preview_heartbeat(line,sizeof line)==0);
    auto dump=[&](){assert(preview_status(json,sizeof json)>0);puts(json);};
    dump();
    unsigned char jpeg[]={1,2,3,4};
    preview_detection(0.12f,jpeg,4,{},"none","");
    dump();
    preview_detection(0.851f,jpeg,4,{10,15,160,120},"offered","12345678-00000001");
    preview_upload("12345678-00000001",jpeg,4,851,true,false);
    preview_progress("sending",1);
    dump();
    jpeg[1]=8;
    preview_detection(0.9f,jpeg,4,{},"busy","");
    dump();
    size_t n;
    auto *old=preview_snapshot(false,"abcdef01",n);
    assert(n==4&&old&&old[1]==2);
    free(old);
    preview_progress("cooldown");
    preview_detection(.65f,jpeg,4,{},"busy","");
    assert(!preview_snapshot(false,"abcdef01",n));
    fake_time+=5000000;
    preview_detection(0,jpeg,4,{},"none","");
    dump();
    auto *now=preview_snapshot(false,"abcdef03",n);
    assert(now&&now[1]==8);
    free(now);
    auto *sent=preview_snapshot(true,"12345678-00000001",n);
    assert(sent&&sent[1]==2);
    free(sent);
    assert(preview_heartbeat(line,sizeof line)>0);
    printf("%s",line);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    p=pathlib.Path(tmp)
    (p/'freertos').mkdir()
    (p/'mock.h').write_text(mock)
    for name in ['esp_err','esp_heap_caps','esp_timer','esp_random','freertos/FreeRTOS','freertos/semphr']:
        (p/(name+'.h')).write_text('#include "mock.h"\n')
    (p/'state.cpp').write_text(body)
    for src in [root/'tests/gate.cpp',p/'state.cpp']:
        exe=p/(src.stem+'.exe')
        if shutil.which('cl'):
            command=['cl','/nologo','/EHsc','/std:c++17','/I'+tmp,'/I'+str(root/'main'),str(src),'/Fe:'+str(exe)]
        else:
            command=['c++','-std=c++17','-I'+tmp,'-I'+str(root/'main'),str(src),'-o',str(exe)]
        subprocess.run(command,check=True,cwd=tmp)
        lines=subprocess.check_output([exe],text=True).splitlines()
    initial,empty,started,waiting,miss=map(json.loads,lines[:5])
    assert initial['age']==-1 and not empty['positive'] and not empty['hit']
    assert started['positive'] and started['box']==[10,15,160,120]
    assert started['transfer']['id']==started['match'] and started['transfer']['parts']==1
    assert waiting['reason']=='pending' and not waiting['match']
    assert miss['reason']=='cooldown' and miss['age']==5 and miss['hits']==3 and not miss['positive']
    assert lines[5]=='BSTAT 5 3 0 650 5'
    print('Passed: threshold, snapshots, crop metadata, queued ID, superseded key, cooldown, heartbeat.')
