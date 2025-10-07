# Vanguard Simulation Mode - Project Implementation Plan

**Project:** Full Simulation Mode Implementation  
**Start Date:** 2025-01-27  
**Estimated Duration:** 10-14 weeks (2.5-3.5 months)  
**Project Manager:** Engineering Team  
**Status:** Planning Phase  

## Executive Summary

This document outlines the complete implementation plan for adding full simulation mode capabilities to the Vanguard Methane Detection System. The simulation mode will enable realistic flight demonstrations, operator training, and development testing without requiring physical hardware.

## Project Structure

### Git Repository Organization

```
main (production-ready code)
├── develop (integration branch)
├── feature/sim-export-enhancement (Phase 1)
├── feature/sim-backend-infrastructure (Phase 2)
├── feature/sim-playback-control (Phase 3)
├── feature/sim-frontend-mode (Phase 4)
├── feature/sim-image-serving (Phase 5)
├── feature/sim-scenario-library (Phase 6)
├── feature/sim-testing-polish (Phase 7)
└── hotfix/* (emergency fixes)
```

### Branch Strategy

- **main**: Production-ready code, only merged from develop
- **develop**: Integration branch for all features
- **feature/***: Individual feature development branches
- **hotfix/***: Critical bug fixes for production

## Implementation Phases

### Phase 1: Data Export Enhancement (Weeks 1-2)
**Branch:** `feature/sim-export-enhancement`  
**Dependencies:** None  
**Deliverables:**
- Simulation package JSON schema
- Flutter export functionality
- Export UI integration
- Sample data validation

**Key Tasks:**
- [ ] Design simulation package JSON schema
- [ ] Implement `exportSimulationPackage()` in Flutter KML service
- [ ] Add export button to Flutter UI
- [ ] Create sample flight data for testing
- [ ] Validate JSON structure and completeness

### Phase 2: Backend Simulation Infrastructure (Weeks 3-5)
**Branch:** `feature/sim-backend-infrastructure`  
**Dependencies:** Phase 1  
**Deliverables:**
- Simulation data source management
- Simulated device implementations
- CLI integration
- Temporal synchronization

**Key Tasks:**
- [ ] Create `SimulationDataSource` class
- [ ] Implement `SimulatedRMLD` device
- [ ] Implement `SimulatedGPSThread`
- [ ] Implement `SimulatedRangefinder`
- [ ] Implement `SimulatedGimbal`
- [ ] Add `--simulate` CLI flag to main.py
- [ ] Ensure temporal synchronization between sensors
- [ ] Test with exported data packages

### Phase 3: Playback Control (Weeks 6-7)
**Branch:** `feature/sim-playback-control`  
**Dependencies:** Phase 2  
**Deliverables:**
- Time control system
- REST API endpoints for playback
- Speed adjustment capabilities
- Seek and loop functionality

**Key Tasks:**
- [ ] Implement `TimeController` for playback management
- [ ] Add REST endpoints for playback control (`/sim/play`, `/sim/pause`, `/sim/speed`, `/sim/seek`)
- [ ] Support speed adjustment (1x, 2x, 5x, 10x)
- [ ] Add pause/resume functionality
- [ ] Implement seek capability
- [ ] Add loop mode
- [ ] Test timing accuracy

### Phase 4: Frontend Simulation Mode (Weeks 8-9)
**Branch:** `feature/sim-frontend-mode`  
**Dependencies:** Phase 3  
**Deliverables:**
- Simulation mode detection
- UI indicators and controls
- Recording modifications
- User experience enhancements

**Key Tasks:**
- [ ] Add simulation mode detection in Flutter API service
- [ ] Display "SIMULATION MODE" banner
- [ ] Add optional playback control UI
- [ ] Disable/mark simulated recordings
- [ ] Test user experience
- [ ] Handle edge cases (disconnection, errors)

### Phase 5: Image Serving (Week 10)
**Branch:** `feature/sim-image-serving`  
**Dependencies:** Phase 4  
**Deliverables:**
- Camera image serving from simulation data
- Image timestamp alignment
- Performance optimization

**Key Tasks:**
- [ ] Implement camera image serving from simulation data
- [ ] Align images with `gas_ts` timestamps
- [ ] Test POI and AOC image display
- [ ] Optimize image loading performance

### Phase 6: Scenario Library (Week 11)
**Branch:** `feature/sim-scenario-library`  
**Dependencies:** Phase 5  
**Deliverables:**
- Demo scenario packages
- Scenario selector UI
- Documentation

**Key Tasks:**
- [ ] Create 3-5 demo scenarios
- [ ] Package pre-made simulation files
- [ ] Add scenario selector UI
- [ ] Document scenario use cases

### Phase 7: Testing & Polish (Weeks 12-14)
**Branch:** `feature/sim-testing-polish`  
**Dependencies:** Phase 6  
**Deliverables:**
- Comprehensive testing suite
- Performance optimization
- Documentation
- User training materials

**Key Tasks:**
- [ ] End-to-end testing
- [ ] Performance optimization
- [ ] Documentation updates
- [ ] User training materials
- [ ] Demo preparation

## Risk Management

### High-Risk Items
1. **Temporal Synchronization**: Complex timing relationships between sensors
2. **Large Data Packages**: Image-heavy flights may create performance issues
3. **Playback Timing Accuracy**: Python timing inconsistencies during accelerated playback

### Mitigation Strategies
1. Use GPS timestamp as master clock with interpolation
2. Implement binary format with compression for large datasets
3. Use monotonic clock and pre-buffering for accurate timing

## Quality Assurance

### Testing Strategy
- **Unit Tests**: Individual component testing
- **Integration Tests**: End-to-end simulation testing
- **Performance Tests**: Large dataset handling
- **User Acceptance Tests**: Demo scenarios

### Code Quality
- Follow existing code standards
- Maintain test coverage >80%
- Use type hints and documentation
- Implement proper error handling

## Communication Plan

### Weekly Reviews
- Monday: Sprint planning and task assignment
- Wednesday: Progress check and blocker resolution
- Friday: Demo and retrospective

### Documentation Updates
- Update this plan weekly
- Maintain changelog for each phase
- Document API changes
- Create user guides

## Success Criteria

### Technical Success
- [ ] All 7 phases completed on time
- [ ] Test coverage >80%
- [ ] Performance meets requirements
- [ ] No breaking changes to existing functionality

### Business Success
- [ ] Demo-ready simulation mode
- [ ] Operator training capability
- [ ] Development testing efficiency
- [ ] Customer support enhancement

## Next Steps

1. **Immediate (This Week)**:
   - Set up feature branches
   - Create detailed task breakdowns
   - Assign team members to phases
   - Begin Phase 1 implementation

2. **Short Term (Next 2 Weeks)**:
   - Complete Phase 1
   - Begin Phase 2 planning
   - Create sample data packages

3. **Medium Term (Next Month)**:
   - Complete Phases 2-3
   - Begin frontend integration
   - Start testing framework

---

**Document Version:** 1.0  
**Last Updated:** 2025-01-27  
**Next Review:** 2025-02-03  
**Status:** Active Planning
