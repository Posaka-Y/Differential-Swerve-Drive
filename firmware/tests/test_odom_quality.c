#include "odom_quality.h"
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <assert.h>

static void check_window(unsigned period) {
    OdomQuality q;
    odom_quality_init(&q);
    int64_t counts[3]={0};
    for(unsigned i=1;i<=2000000U/period;i++){
        float gyro=.09f+(i%2 ? .00001f : -.00001f);
        odom_quality_step(&q,9000000ULL+i*period,0,counts,gyro,1,0);
        if(i*period<2000000U)assert(!q.bias_valid);
        if(i*period==2000000U-2*period)
            assert(fabsf(q.bias_m2/q.stationary_samples-1e-10f)<1e-12f);
    }
    if(period==50000){
        assert(!q.bias_valid);
        for(unsigned i=41;i<=50;i++)odom_quality_step(&q,9000000ULL+i*period,0,counts,.09f,1,0);
    }
    assert(q.bias_valid && q.stationary_valid && fabsf(q.bias-.09f)<1e-6f);
}

/* Native replay of saved MCU records; not bit-exact live sample phase. */
int main(int argc,char **argv) {
    check_window(1000);
    check_window(20000);
    check_window(50000);
    uint32_t selftest=odom_quality_selftest();
    if(selftest){printf("{\"selftest\":%u}\n",selftest);return 1;}
    if(argc==1){puts("{\"selftest\":0}");return 0;}
    FILE *f=fopen(argv[1],"r");if(!f)return 2;
    char line[1024];if(!fgets(line,sizeof(line),f)){fclose(f);return 3;}
    OdomQuality s;odom_quality_init(&s);uint64_t previous_imu=0;unsigned samples=0,flagged=0;
    while(fgets(line,sizeof(line),f)) {
        uint64_t enc,timu;int64_t counts[3];int temp,ax,ay,az,gx,gy,gz;unsigned flags,seq,reserved;
        int n=sscanf(line,"%" SCNu64 ",%" SCNu64 ",%" SCNd64 ",%" SCNd64 ",%" SCNd64 ",%d,%d,%d,%d,%d,%d,%d,%u,%u,%u",
                     &enc,&timu,&counts[0],&counts[1],&counts[2],&temp,&ax,&ay,&az,&gx,&gy,&gz,&flags,&seq,&reserved);
        if(n!=15){fclose(f);return 4;}
        if(timu<=previous_imu||flags!=1)continue;
        previous_imu=timu;
        float norm=((float)ax*ax+(float)ay*ay+(float)az*az)/(2048.f*2048.f);
        float gyro=-(float)gz*(2000.f/32768.f)*(3.14159265358979323846f/180.f);
        float yaw=-(float)(counts[1]+counts[2])*(58.f*3.14159265358979323846f/8192.f)/160.f;
        odom_quality_step(&s,enc,yaw,counts,gyro,norm,0);
        ++samples;if(s.inconsistent)++flagged;
    }
    fclose(f);
    printf("{\"selftest\":0,\"samples\":%u,\"bias_valid\":%u,\"bias_degps\":%.6f,\"inconsistent_samples\":%u,\"residual_degps\":%.6f}\n",
           samples,s.bias_valid,s.bias*57.295779513f,flagged,s.residual*57.295779513f);
    return 0;
}
