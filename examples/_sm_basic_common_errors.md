# Common Errors

> **Help path:** CODESYS Offline Help › SoftMotion › CODESYS SoftMotion › CODESYS Softmotion Basic › Diagnosis › Common Errors
> **Source:** `softmotion/_sm_basic_common_errors.html` · **Version:** V4.20.0.0

This page describes common errors when using CODESYS Softmotion Basic, their causes, and possible actions to take to correct the error. For a list of all possible errors with a brief description, see the library documentation: [SMC_ERROR](lib:SM3_Error/SMC_ERROR.html)

**`SMC_DI_AXIS_ERROR`**

*Description and Causes:*

The drive has reported an error.

Possible causes:

- Position lag
- Limit switch
- Overload (I²t error)

*Actions:*

Check which error the drive is reporting. The error can be read from the display of the drive (if available) or by fetching with the `MC_ReadAxisError` function block.

**`SMC_AXIS_ERROR_DURING_MOTION`**

*Description and Causes:*

The drive has reported an error. During a movement, the active motion block returns this error.

*Actions:*

See the actions for the error `SMC_DI_AXIS_ERROR`.

**`SMC_FB_WASNT_CALLED_DURING_MOTION`**

*Description and Causes:*

The function block which controls the active movement has not been called in the current cycle.

Possible causes:

- The call order for buffered movements or blending movements is incorrect. The function block instance of the subsequent movement must not be called earlier than the function block instance which commanded the previous movement.

*Actions:*

- In SoftMotion version 4.15.0.0 and higher, the log message for this error contains the instance path to the affected function block.
- In the application, check for the reason why the function block was not called cyclically.
- Fix the call so that it is done cyclically (at least as long as the block is in use).

**`SMC_BLOCKING_MC_STOP_WASNT_CALLED`**

*Description and Causes:*

During an active stop, the associated function block `MC_Stop` was not called in the current cycle.

*Actions:*

See the actions for the error `SMC_FB_WASNT_CALLED_DURING_MOTION`.

**`SMC_AXIS_NOT_READY_FOR_MOTION`**

*Description and Causes:*

The axis is not ready for use and cannot execute the desired movement.

Possible causes:

- The axis is not in an operational state for the respective movement (for example, `power_off` or `errorstop`).
- The axis is in an error state and all buffered movements return this error.
- The axis is in the `stopping` state (during an active `MC_Stop`) and a new aborting movement is commanded.

*Actions:*

Check the state of the axis:

- Is the axis in an operational state by `MC_Power`?
- Is the axis in the `errorstop` state? If so, then identify the axis error and correct it.
- Does the axis state match the commanded movement? For example, `MC_CamOut` can be commanded only when the axis is in the state of the synchronized movement.

**`SMC_FB_CALLED_FROM_WRONG_TASK`**

*Description and Causes:*

The SoftMotion block was called from a task which does not correspond to the bus task of the axis.

Because the SoftMotion blocks change values in the axis, inconsistent states can occur if calls are made from tasks other than the bus task. This can lead to undefined errors, which is prevented by this error.

*Actions:*

- Check the log: The affected axis and block instance are logged.
- Remove the call from the incorrect task.

**`SMC_DI_FIELDBUS_LOST_SYNCRONICITY`**

*Description and Causes:*

Occurs when using EtherCAT with distributed clocks if the frame from the controller to the drive has not been received on time (within the defined time window ("SyncWindow") or has not been received at all.

Possible causes:

- Real-time problems:

    - The task jitter is too high.
    - The task priority of the EtherCAT task is too low.
    - Other fieldbuses (for example, Modbus) or lengthy operations in addition to the control tasks (for example, file access) in the EtherCAT task
    - Modbus is executed in another task, but the I/O channels it uses are also referenced in the EtherCAT task.
    - Especially with Linux operating systems, the configuration of the system (for example, IRQ priorities)
- Communication problem with the EtherCAT slave: Connection interrupted, problems with electromagnetic compatibility (EMC), etc.

*Actions:*

Check for the cause of the behavior. The following functions can help you with this:

- The [Status page](_ecat_diagnosis_gui_status_page.md) of the EtherCAT Master
- Analysis of the cycle and jitter times of the EtherCAT task in the [Task configuration](_cds_obj_task_config_monitor.md)

Possible actions for real-time problems:

- Optimize the real time. To do this, follow the instructions in [Performance Optimization](_rtsl_performance_optimization_linux.md).
- Increase the cycle time of the EtherCAT task.
- Increase `DCInSyncWindow` of the EtherCAT Master. See: [IoDrvEtherCAT.DCInSyncWindow (PROP)](lib:pou-IoDrvEtherCAT/DCInSyncWindow.html)
- Enable `FrameAtTaskStart` for the EtherCAT Master. See: [IoDrvEtherCAT.FrameAtTaskStart (PROP)](lib:pou-IoDrvEtherCAT/FrameAtTaskStart.html)
- If the drive can handle the synchronization problems, then the synchronization check can be disabled by means of [SMC_Set_ETC_DCSyncSupervision](lib:SMC_Set_ETC_DCSyncSupervision.html).

**`SMC_DI_SWLIMITS_EXCEEDED`**

*Description and Causes:*

The axis moves in the direction of the positive or negative software limit switch and will exceed it with the current dynamics. The error also triggers before the actual limit switch position because the required deceleration distance is also included in the calculation.

*Actions:*

- Check whether or not the movement is desired in this position range.
- If necessary, adjust the negative and/or positive software limit switch position. See [Tab: General](_sm_edt_drive_general.md)

**`SMC_DI_HWLIMITS_EXCEEDED`**

*Description and Causes:*

The positive or negative hardware limit switch has triggered and the axis moves in the direction of this limit switch.

*Actions:*

- Check the commanded position of the movement. This should not exceed the positions of the hardware limit switches.
- If the movement is OK, then check the signals of the hardware limit switches.

**`SMC_MOVING_WITHOUT_ACTIVE_MOVEMENT`**

*Description and Causes:*

There is no active movement, but the set velocity is not equal to zero and the axis is in an operating state in which the set values are followed.

Possible causes:

- When using `MC_PositionProfile`, `MC_VelocityProfile`, or `MC_AccelerationProfile`, the axis must come to a standstill at the end of this movement or a subsequent movement must be commanded in the same cycle. Otherwise this error is returned.

*Actions:*

Check the cause of the problem:

- Incorrect call order for buffered and blending movements: Adjust the call order. For more information, see the section [Execution Order of Movement Function Blocks](_sm_buffermode_execution_order.md).
- `MC_PositionProfile`, `MC_VelocityProfile`, or `MC_AccelerationProfile` is used and no standstill is reached at the end: Adjust the profile accordingly so that standstill is reached at the end. Or instead use [Cams](_sm_f_cam.md), which cover a similar use case to these function blocks, but are more flexible and easier to use.
