#pragma once
#include "drive_v3_app.h"
#include <cmath>
// Independent lifted axes. Use the same rounded loads as swerve_plant.cpp.
// The light module is a sensitivity case, with no claim about tire forces.
struct Axis {
    double angle=0,s=0,w=0,is=0,iw=0;
    drive_sample_t sample() const {
        return {float(std::round(angle*4096/360)*360/4096),int16_t(std::lround((s+w)*19)),
                int16_t(std::lround((s-w)*19)),true,true,true,{}};
    }
    void advance(int i, const unit_control_output_t &o, double mass, double friction) {
        static constexpr double fit[][9]={
            {2.515,.174,373,10.30,1.900,.345,171,11.88,-.645},
            {2.889,1.140,343,11.82,2.164,.062,175,10.18,-.443},
            {3.065,.361,622,11.62,1.516,6.296,213,6.78,.584}};
        auto &p=fit[i];
        is+=(.5*(o.motor1_current+o.motor2_current)-is)/p[3];
        iw+=(.5*(o.motor1_current-o.motor2_current)-iw)/p[7];
        double ds=(is-friction*(p[1]*s+p[2]*std::tanh(s)))/(mass*p[0]);
        double dw=(iw-friction*(p[5]*w+p[6]*std::tanh(w))-mass*p[8]*ds)/(mass*p[4]);
        angle+=(s+.0005*ds)*.006*DSD_DRIVE_STEER_RATIO;
        s+=.001*ds;
        w+=.001*dw;
    }
};

