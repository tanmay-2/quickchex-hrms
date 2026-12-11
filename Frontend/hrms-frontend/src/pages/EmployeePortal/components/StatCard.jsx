/**
 * File: Frontend/hrms-frontend/src/pages/EmployeePortal/components/StatCard.jsx
 * Purpose: Compact KPI stat card component for EmployeePortal dashboards.
 * Connected files: EmployeePortal Dashboard.jsx.
 */
// UI Components:
//   • <StatCard />
// ==============================================================================

import React from 'react';
export default function StatCard({icon:Icon, label, value, helper, tone='purple'}) { return <div className="stat-card">
  <div className={`stat-icon ${tone}`}><Icon size={19}/></div>
  <div className="stat-copy"><span>{label}</span><strong>{value}</strong><small>{helper}</small></div>
</div> }
