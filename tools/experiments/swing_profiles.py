"""Offline swing reference: sine-acceleration ramps and constant-speed cruise.

Acceleration is continuous at joins. Velocity and acceleration limits are
independently reached when distance >= pi*vmax**2/(2*amax). Reference maxima
are reported after sample-grid time stretching; they are not motor guarantees.
"""
import math


def leg_spec(distance, vmax, amax, hz=50):
    if not all(math.isfinite(x) and x>0 for x in (distance,vmax,amax,hz)):
        raise ValueError('Positive finite profile settings required')
    peak=min(vmax,math.sqrt(2*amax*distance/math.pi))
    ramp=math.pi*peak/(2*amax)
    cruise=max(0.,distance/peak-ramp)
    ideal=2*ramp+cruise
    steps=math.ceil(ideal*hz)
    stretch=(steps/hz)/ideal
    return dict(distance_rad=distance,ramp_s=ramp,cruise_s=cruise,
                ideal_duration_s=ideal,duration_s=steps/hz,steps=steps,
                stretch=stretch,peak_velocity_radps=peak/stretch,
                peak_acceleration_radps2=amax/stretch**2,
                requested_speed_reachable=cruise>1e-9)


def leg_sample(t, spec):
    s=spec;u=max(0.,min(s['ideal_duration_s'],t/s['stretch']))
    ramp=s['ramp_s'];end=s['ideal_duration_s']
    peak=s['peak_velocity_radps']*s['stretch']
    def accelerating(z):
        w=math.pi*z/ramp
        q=peak/2*(z-ramp/math.pi*math.sin(w))
        v=peak/2*(1-math.cos(w))
        a=peak*math.pi/(2*ramp)*math.sin(w)
        return q,v,a
    if u<ramp:
        q,v,a=accelerating(u)
    elif u<=ramp+s['cruise_s']:
        q=peak*ramp/2+peak*(u-ramp);v=peak;a=0.
    else:
        q,v,a=accelerating(end-u);q=s['distance_rad']-q;a=-a
    return q,v/s['stretch'],a/s['stretch']**2


def smooth_trajectory(amplitude, vmax, amax, hz=50):
    spec=leg_spec(amplitude,vmax,amax,hz)
    rows=[]
    def hold(q,seconds,label):
        for _ in range(round(seconds*hz)):rows.append((len(rows)/hz,label,q,0.,0.))
    hold(0.,2.,'initial_hold')
    for start,end,label,hold_s in [(0.,amplitude,'to_positive',1.),
                                  (amplitude,0.,'positive_to_zero',1.),
                                  (0.,-amplitude,'to_negative',1.),
                                  (-amplitude,0.,'negative_to_zero',2.)]:
        sign=1. if end>start else -1.
        for k in range(1,spec['steps']+1):
            q,v,a=leg_sample(k/hz,spec)
            rows.append((len(rows)/hz,label,start+sign*q,sign*v,sign*a))
        hold(end,hold_s,label+'_hold')
    return rows


def continuous_trajectory(amplitude,vmax,amax,hz=50):
    """Slow approach/return, four full-span sweeps; no zero/endpoint dwell.
    Velocity reaches zero only at +/-amplitude for smooth physical reversal.
    """
    rows=[]
    def hold(q,seconds,label):
        for _ in range(round(seconds*hz)):rows.append((len(rows)/hz,label,q,0.,0.))
    def move(start,end,speed,accel,label):
        spec=leg_spec(abs(end-start),speed,accel,hz);sign=1 if end>start else -1
        for k in range(1,spec['steps']+1):
            q,v,a=leg_sample(k/hz,spec)
            rows.append((len(rows)/hz,label,start+sign*q,sign*v,sign*a))
    hold(0,1,'initial_hold')
    move(0,-amplitude,min(vmax,.2),min(amax,.4),'approach_negative')
    hold(-amplitude,.5,'ready_hold')
    for i in range(4):
        start=-amplitude if i%2==0 else amplitude
        move(start,-start,vmax,amax,f'sweep_{i+1}')
    move(-amplitude,0,min(vmax,.2),min(amax,.4),'return_zero')
    hold(0,2,'final_hold')
    return rows
