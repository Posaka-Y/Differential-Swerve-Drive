#include "swerve_plant.h"
#include <cstdio>
#include <cmath>
int main(){
    for(int variant=0;variant<4;variant++){
        sil::Plant p(90,sil::WheelFF::Analytic);
        for(int i=0;i<3;i++){
            auto &c=p.modules[i].unit.controller.config;
            if(variant>=1)c.drive_coulomb_ff_current=0;
            if(variant>=2)c.drive_viscous_ff_current_per_mode_rpm=0;
            if(variant>=3)c.drive_stuck_ki_multiplier=1;
            int first=-1;
            double peak=0;
            for(int n=-300;n<=355;n++){
                const double target=n<0 ? 0 : std::fmin(18.364,1+n/5);
                p.step(i,{90,target},0,0,0);
                if(p.wheels[i].rpm>=5 && first<0)first=n;
                peak=std::fmax(peak,p.wheels[i].rpm);
            }
            std::printf("%d D%d first5=%d peak=%.2f final=%.2f\n",variant,i+1,first,peak,p.wheels[i].rpm);
        }
    }
}
